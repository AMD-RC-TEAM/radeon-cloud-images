"""Qwen4-35B text QSA for the SGLang paged KV pool (single GPU).

The GGUF projections follow HF's split-half partial RoPE convention. GGUF
already stores 1 + gamma for the four zero-centred RMS norms. No padding
tokens are present in the packed SGLang input.
"""
import os

import torch
import torch.nn.functional as F
import triton
import triton.language as tl


@triton.jit
def _gqa(Q, K, V, OUT, TABLE, STRIDE, SLOTS, POS, SEL,
         SPARSE: tl.constexpr, N: tl.constexpr):
    # One query token and one KV head. Tile the 8 shared query heads to
    # the minimum dot size and stream only the selected physical KV rows.
    t = tl.program_id(0)
    kv = tl.program_id(1)
    slot = tl.load(SLOTS + t).to(tl.int64)
    length = tl.load(POS + t).to(tl.int32) + 1
    h = tl.arange(0, 16)
    d = tl.arange(0, 256)
    ptr = (t * 16 + 8 * kv + h[:, None]) * 256 + d[None, :]
    q = tl.load(Q + ptr, h[:, None] < 8, 0.)
    acc = tl.full((16, 256), 0., tl.float32)
    den = tl.full((16,), 0., tl.float32)
    mx = tl.full((16,), -float("inf"), tl.float32)
    count = tl.minimum(length, 2051) if SPARSE else length
    for start in range(0, count, N):
        n = start + tl.arange(0, N)
        if SPARSE:
            ix = tl.load(SEL + t * 2051 + n, n < count, -1)
            ix = tl.where(length <= 2051, n, ix)
        else:
            ix = n
        valid = (ix >= 0) & (ix < length)
        row = tl.load(TABLE + slot * STRIDE + ix, valid, 0).to(tl.int32)
        offset = (row[:, None] * 2 + kv) * 256 + d[None, :]
        k = tl.load(K + offset, valid[:, None], 0.)
        score = tl.dot(q, tl.trans(k)) * (1.4426950408889634 / 16.)
        score = tl.where(valid[None, :], score, -float("inf"))
        peak = tl.maximum(mx, tl.max(score, 1))
        scale = tl.exp2(mx - peak)
        p = tl.exp2(score - peak[:, None])
        den = den * scale + tl.sum(p, 1)
        v = tl.load(V + offset, valid[:, None], 0.)
        acc = tl.dot(p.to(v.dtype), v, acc * scale[:, None])
        mx = peak
    tl.store(OUT + ptr, acc / den[:, None], h[:, None] < 8)


def _rms(x, w):
    u = x.float()
    return (u * torch.rsqrt(u.square().mean(-1, keepdim=True) + 1e-6)
            * w.float()).to(x.dtype)


def _rotate(x, cs):
    c, s = cs
    a, b, rest = x.split((32, 32, x.shape[-1] - 64), -1)
    return torch.cat((a * c - b * s, b * c + a * s, rest), -1)


def _torch_gqa(q, k, v, table, slots, pos, sel, max_length):
    # Bounded reference fallback for kernel debugging.
    y = torch.empty_like(q)
    for a in range(0, len(q), 16):
        r = slice(a, a + 16)
        ids = (torch.arange(max_length, device=q.device)[None, :]
               if sel is None else sel[r])
        valid = (ids >= 0) & (ids <= pos[r, None])
        rows = table[slots[r, None], ids.masked_fill(~valid, 0)]
        score = torch.einsum("tmhd,tnmd->tmhn", q[r].reshape(-1, 2, 8, 256),
                             k[rows]).float() / 16.
        probs = score.masked_fill_(~valid[:, None, None, :], -torch.inf).softmax(-1)
        y[r] = torch.einsum("tmhn,tnmd->tmhd", probs.to(q.dtype), v[rows]).reshape(-1, 16, 256)
    return y


class Attention:
    def __init__(self, w):
        self.w = w
        self.layer_idx = 0
        self.cache = None
        self.torch_path = os.getenv("RC_QSA_TORCH") == "1"
        dev = w["attn_q"].device
        self.freq = 1. / (10000000. ** (torch.arange(32, device=dev, dtype=torch.float32) / 32))
        self.offsets = torch.arange(4, device=dev, dtype=torch.int32)

    def free(self, slot):
        # All rows are addressed by the SGLang cache allocator. Each
        # physical row is overwritten before a new request can read it.
        pass

    def _cs(self, positions, dtype):
        angles = positions[:, None, None].float() * self.freq
        return angles.cos().to(dtype), angles.sin().to(dtype)

    def _select(self, x, cs, pos, table, b):
        # Until 512 groups have filled, all causal tokens are included.
        # Save the raw index keys now, pool them only on crossing the budget.
        end = [a + n for a, n in zip(b.starts, b.lens)]
        self.cache.index_copy_(0, b.out_cache_loc.long(), F.linear(x, self.w["indexer.k_proj"]))
        if max(end) <= 2051:
            return None

        iq = F.linear(x, self.w["indexer.q_proj"]).reshape(-1, 4, 128)
        iq = _rotate(_rms(iq, self.w["indexer.q_norm"]), cs)
        sel = torch.empty((len(x), 2051), device=x.device, dtype=torch.int32)
        cursor = 0
        for slot, a, n, stop in zip(b.slots, b.starts, b.lens, end):
            # Only the prefix up to 'stop' is live in the slot's page table.
            pages = table[slot, :stop]
            sl = slice(cursor, cursor + n)
            cursor += n
            if stop <= 2051:
                sel[sl] = torch.arange(2051, device=x.device, dtype=torch.int32)
                continue
            first_group = 0 if a <= 2051 else a // 4
            groups = stop // 4
            if groups > first_group:
                # The completed group's first row now holds its compressed
                # key. An unfinished group keeps its raw tail across calls.
                rows = pages[first_group * 4:groups * 4].long()
                keys = self.cache[rows].view(-1, 4, 128).float().mean(1).to(x.dtype)
                keys = _rms(keys, self.w["indexer.k_norm"])
                base = torch.arange(first_group, groups, device=x.device) * 4
                keys = _rotate(keys[:, None], self._cs(base, x.dtype))
                self.cache.index_copy_(0, rows[::4], keys[:, 0])
            bank = self.cache[pages[:groups * 4:4]].float().t()
            # Limit temporary score memory, even on a large prefill chunk.
            for st in range(sl.start, sl.stop, 128):
                r = slice(st, min(sl.stop, st + 128))
                count = pos[r, None] + 1
                complete = count // 4
                scores = (iq[r].reshape(-1, 128).float() @ bank).reshape(-1, 4, groups)
                scores = scores.relu_().sum(1)
                candidates = torch.arange(groups, device=x.device)
                # ReLU produces many exact ties at zero. The ROCm topk
                # tie order varies across calls, so rank those groups in
                # chronological order, strictly below every positive score.
                scores = torch.where(scores == 0, -(1. + candidates.float()), scores)
                scores.masked_fill_(candidates >= complete, -torch.inf)
                # Sorting keeps valid groups first on chunks spanning the
                # dense/sparse boundary. Include the unfinished group separately.
                best = scores.topk(512, dim=1, sorted=True)
                selected = (best.indices.to(torch.int32)[..., None] * 4 + self.offsets)
                selected.masked_fill_(best.values[..., None] == -torch.inf, -1)
                sel[r, :2048] = selected.flatten(1)
                tail = complete * 4 + self.offsets[:3]
                sel[r, 2048:] = tail.masked_fill(tail >= count, -1)
        return sel

    def __call__(self, x, positions, b):
        w = self.w
        pos = positions.reshape(-1).contiguous()
        cs = self._cs(pos, x.dtype)
        q, gate = F.linear(x, w["attn_q"]).view(-1, 16, 512).chunk(2, -1)
        q = _rotate(_rms(q, w["attn_q_norm"]), cs).contiguous()
        k = F.linear(x, w["attn_k"]).view(-1, 2, 256)
        k = _rotate(_rms(k, w["attn_k_norm"]), cs)
        v = F.linear(x, w["attn_v"]).view(-1, 2, 256)
        pool = b.token_to_kv_pool
        kc = pool.get_key_buffer(self.layer_idx)
        vc = pool.get_value_buffer(self.layer_idx)
        if self.cache is None:
            assert kc.is_contiguous() and vc.is_contiguous() and kc.shape[1:] == (2, 256)
            self.cache = x.new_empty((len(kc), 128))
        rows = b.out_cache_loc.long()
        kc.index_copy_(0, rows, k.to(kc.dtype))
        vc.index_copy_(0, rows, v.to(vc.dtype))
        table = b.req_to_token_pool.req_to_token
        slots = b.req_pool_indices
        if len(slots) != len(x):
            lengths = torch.tensor(b.lens, device=x.device)
            slots = torch.repeat_interleave(slots, lengths, output_size=len(x))
        sel = self._select(x, cs, pos, table, b)
        if self.torch_path:
            last = max(a + n for a, n in zip(b.starts, b.lens))
            y = _torch_gqa(q, kc, vc, table, slots, pos, sel, last)
        else:
            y = torch.empty_like(q)
            _gqa[(len(x), 2)](q, kc, vc, y, table, table.stride(0), slots.contiguous(),
                              pos, sel, sel is not None, 32, num_warps=4)
        return F.linear((y * gate.sigmoid()).reshape(-1, 4096), w["attn_output"])
