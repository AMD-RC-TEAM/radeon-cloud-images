"""Single-device Qwen4 MoE. Only weight metadata uses gguf, no external engine.

Retain K-block integers for affine Q4_K/Q5_K. Expand non-linear IQ4_XS
and symmetric Q6_K to signed bytes, avoiding a table lookup per multiply.
All projection kernels dequantize directly into registers.
"""
import numpy as np
import torch
import triton
import triton.language as tl


@triton.jit
def _pack(R, D, L, H, S, Table, MODE: tl.constexpr):
    block = tl.program_id(0) * 4 + tl.arange(0, 1024) // 256
    i = tl.arange(0, 1024) % 256
    out = block * 256 + i
    if MODE == 4 or MODE == 5:
        stride: tl.constexpr = 144 if MODE == 4 else 176
        p = block * stride
        g = i // 32
        # Original nibble ordering is lower 32 followed by upper 32.
        z = tl.load(R + p + stride - 128 + i // 64 * 32 + i % 32).to(tl.int32)
        q = (z >> ((g % 2) * 4)) & 15
        # Adjacent k values are consecutive nibbles after packing.
        even, odd = tl.split(tl.reshape(q, (512, 2)))
        tl.store(L + tl.program_id(0) * 512 + tl.arange(0, 512), even | (odd << 4))
        if MODE == 5:
            z = (tl.load(R + p + 16 + i % 32).to(tl.int32) >> g) & 1
            bits = tl.sum(tl.reshape(z << (i % 8), (128, 8)), axis=1)
            tl.store(H + tl.program_id(0) * 128 + tl.arange(0, 128), bits)

        a = tl.load(R + p + 4 + g % 4).to(tl.int32)
        b = tl.load(R + p + 8 + g % 4).to(tl.int32)
        c = tl.load(R + p + 12 + g % 4).to(tl.int32)
        sc = tl.where(g < 4, a & 63, (c & 15) | ((a >> 2) & 48))
        mn = tl.where(g < 4, b & 63, (c >> 4) | ((b >> 2) & 48))
        scale = tl.load(D + p // 2).to(tl.float32) * sc
        bias = tl.load(D + p // 2 + 1).to(tl.float32) * mn
        tl.store(S + out // 32 * 2, scale, i % 32 == 0)
        tl.store(S + out // 32 * 2 + 1, bias, i % 32 == 0)
    elif MODE == 6:
        p = block * 210
        lo = tl.load(R + p + i // 128 * 64 + i % 64).to(tl.int32)
        hi = tl.load(R + p + 128 + i // 128 * 32 + i % 32).to(tl.int32)
        q = ((lo >> (i // 64 % 2 * 4)) & 15) | (((hi >> (i // 32 % 4 * 2)) & 3) << 4)
        tl.store(L + out, q - 32)
        sc = tl.load(R + p + 192 + i // 16).to(tl.int8).to(tl.float32)
        scale = tl.load(D + p // 2 + 104).to(tl.float32) * sc
        tl.store(S + out // 16, scale, i % 16 == 0)
    else:
        p = block * 136
        g = i // 32
        hi = tl.load(R + p + 2 + g // 4).to(tl.int32)
        lo = tl.load(R + p + 4 + g // 2).to(tl.int32)
        sc = (((lo >> (g % 2 * 4)) & 15) | (((hi >> (g % 4 * 2)) & 3) << 4)) - 32
        scale = tl.load(D + p // 2).to(tl.float32) * sc
        tl.store(S + out // 32, scale, i % 32 == 0)
        z = tl.load(R + p + 8 + g * 16 + i % 16).to(tl.int32)
        q = tl.load(Table + ((z >> (i // 16 % 2 * 4)) & 15))
        tl.store(L + out, q)


def _convert(tensors):
    mode = {"Q4_K": 4, "Q5_K": 5, "Q6_K": 6, "IQ4_XS": 8}[tensors[0].tensor_type.name]
    k, n, e = map(int, tensors[0].shape)
    assert k % 256 == 0 and n % 64 == 0 and e == 256
    n *= len(tensors)
    device = torch.device("cuda")
    low = torch.empty((e, n, k // 2 if mode < 6 else k),
                      dtype=torch.uint8 if mode < 6 else torch.int8, device=device)
    high = torch.empty((e, n, k // 8 if mode == 5 else 0), dtype=torch.uint8, device=device)
    scales = torch.empty((e, n, k // (32 if mode == 8 else 16)), dtype=torch.float16, device=device)
    lut = torch.tensor([-127,-104,-83,-65,-49,-35,-22,-10,1,13,25,38,53,69,89,113],
                       device=device, dtype=torch.int8)
    # Lay out gate and up next to each other inside each expert.
    for j, tensor in enumerate(tensors):
        assert tensor.tensor_type == tensors[0].tensor_type
        t = torch.from_numpy(np.asarray(tensor.data)).to(device)
        size = n // len(tensors)
        cols = slice(j * size, (j + 1) * size)
        outputs = [v[:, cols] for v in (low, high, scales)]
        dst = [torch.empty_like(v, memory_format=torch.contiguous_format) if len(tensors) > 1 else v for v in outputs]
        _pack[(e * size * k // 1024,)](t, t.view(torch.float16), *dst, lut, mode)
        if len(tensors) > 1:
            for v, packed in zip(outputs, dst):
                v.copy_(packed)
        del t, dst
    return low, high if mode == 5 else low, scales, mode


def prepare(gate, up, down):
    return _convert((gate, up)), _convert((down,))


@triton.jit
def _weight(L, H, S, idx, MODE: tl.constexpr):
    if MODE == 4 or MODE == 5:
        q = (tl.load(L + idx // 2).to(tl.int32) >> (idx % 2 * 4)) & 15
        if MODE == 5:
            q = q | (((tl.load(H + idx // 8).to(tl.int32) >> (idx % 8)) & 1) << 4)
        s = tl.load(S + idx // 32 * 2).to(tl.float32)
        b = tl.load(S + idx // 32 * 2 + 1).to(tl.float32)
        w = q * s - b
    else:
        group: tl.constexpr = 32 if MODE == 8 else 16
        w = tl.load(L + idx).to(tl.float32) * tl.load(S + idx // group).to(tl.float32)
    return w


@triton.jit
def _gemv(X, L, H, S, Ids, Y, MODE: tl.constexpr, DIV: tl.constexpr, N: tl.constexpr,
          K: tl.constexpr, BN: tl.constexpr, BK: tl.constexpr):
    row = tl.program_id(1)
    expert = tl.load(Ids + row).to(tl.int32)
    n = tl.program_id(0) * BN + tl.arange(0, BN)
    partial = tl.full((BN, BK), 0., tl.float32)
    for i in tl.range(0, K, BK, num_stages=1):
        k = i + tl.arange(0, BK)
        w = _weight(L, H, S, (expert * N + n[:, None]) * K + k[None, :], MODE)
        x = tl.load(X + row // DIV * K + k).to(tl.float32)
        partial += w * x[None, :]
    tl.store(Y + row * N + n, tl.sum(partial, axis=1))


@triton.jit
def _gemm(X, L, H, S, Order, Offsets, Blocks, Experts, Y, MODE: tl.constexpr,
          DIV: tl.constexpr, N: tl.constexpr, K: tl.constexpr,
          BM: tl.constexpr, BN: tl.constexpr, BK: tl.constexpr):
    block = tl.program_id(1)
    expert = tl.load(Experts + block)
    if expert >= 256:
        return
    first_block = tl.load(Blocks + expert)
    start = tl.load(Offsets + expert)
    stop = tl.load(Offsets + expert + 1)
    m = start + (block - first_block) * BM + tl.arange(0, BM)
    rows = tl.load(Order + m, m < stop, 0)
    n = tl.program_id(0) * BN + tl.arange(0, BN)
    acc = tl.full((BM, BN), 0., tl.float32)
    for i in tl.range(0, K, BK, num_stages=1):
        k = i + tl.arange(0, BK)
        w = _weight(L, H, S, (expert * N + n[:, None]) * K + k[None, :], MODE)
        x = tl.load(X + rows[:, None] // DIV * K + k[None, :])
        acc = tl.dot(x, tl.trans(w.to(x.dtype)), acc)
    tl.store(Y + rows[:, None] * N + n[None, :], acc, m[:, None] < stop)


def routed(x, weights, ids, probs):
    x = x.contiguous()
    ids = ids.contiguous().view(-1)
    t = x.shape[0]
    assert ids.numel() == 8 * t
    if not t:
        return x
    bm = 16
    use_mm = t >= 64
    if use_mm:
        # Static upper bound on tiles avoids synchronizing with the GPU.
        sorted_ids, order = ids.to(torch.int32).sort()
        order = order.int()
        boundaries = torch.arange(257, device=x.device, dtype=torch.int32)
        offsets = torch.searchsorted(sorted_ids, boundaries, out_int32=True)
        counts = (offsets[1:] - offsets[:-1] + bm - 1) // bm
        blocks = torch.nn.functional.pad(counts.cumsum(0, dtype=torch.int32), (1, 0))
        index = torch.arange(ids.numel() // bm + 256, device=x.device, dtype=torch.int32)
        experts = torch.searchsorted(blocks[1:], index, right=True, out_int32=True)

    def project(inp, packed, div):
        low, high, scales, mode = packed
        n, k = low.shape[1], inp.shape[1]
        y = x.new_empty((ids.numel(), n))
        if use_mm:
            _gemm[(n // 32, experts.numel())](inp, low, high, scales, order, offsets,
                blocks, experts, y, mode, div, n, k, bm, 32, 64, num_warps=2)
        else:
            bn, bk, warps = (16, 128, 4) if mode == 6 else (4, 256, 2)
            _gemv[(n // bn, ids.numel())](inp, low, high, scales, ids, y, mode, div,
                                          n, k, bn, bk, num_warps=warps)
        return y

    gate, up = project(x, weights[0], 8).chunk(2, -1)
    hidden = torch.nn.functional.silu(gate) * up
    out = project(hidden, weights[1], 1).view(t, 8, -1)
    return (out * probs.unsqueeze(-1)).sum(dim=1).to(x.dtype)
