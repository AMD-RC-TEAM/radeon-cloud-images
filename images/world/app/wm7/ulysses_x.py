"""wm6.ulysses self-attention with the q/k/v all-to-all overlapped with the GEMMs, and/or one fused q/k/v GEMM.

  overlap  k and v are computed and their all-to-all is issued async (RCCL's own stream) while q's GEMM runs;
           then q's all-to-all, then wait. Same GEMMs, same bytes moved, so the latents stay bit-identical.
  qkv      one F.linear against cat[q.w, k.w, v.w] (9216 x 3072) split into three, then the qk norms.
           A new GEMM shape: pin it with wm7.pin first (ranks only use pinned hk decisions).

install() swaps wm6.ulysses._self_attn (looked up at call time by wm6's block forward) and wraps
wm6.ulysses.shard_model so the fused weights are built right after the q/k/v modules are shadowed.
"""
import torch
import torch.distributed as dist
import torch.nn.functional as F

from wm6 import ulysses

OPTS = dict(qkv=False, overlap=False)


def fused_weights(q, k, v):
    w = torch.cat([q.weight, k.weight, v.weight], dim=0).contiguous()
    b = torch.cat([q.bias, k.bias, v.bias], dim=0).contiguous() if q.bias is not None else None
    return w, b


def fuse_qkv(attn):
    q_, k_, v_ = attn._sp_real[:3]
    object.__setattr__(attn, "_wm7_qkv", fused_weights(q_, k_, v_))


def _send(t, world):
    """wm6.ulysses.seq_to_head's send layout for [t, B, Ls, n, d]."""
    tt, b, ls, n, d = t.shape
    return t.view(tt, b, ls, world, n // world, d).permute(3, 0, 1, 2, 4, 5).contiguous()


def _recv(x, world):
    _, tt, b, ls, h, d = x.shape
    return x.permute(1, 2, 0, 3, 4, 5).reshape(tt, b, world * ls, h, d)


def _project(attn, xn):
    q_, k_, v_, _, norm_q, norm_k = attn._sp_real
    if OPTS["qkv"]:
        w, b = attn._wm7_qkv
        q, k, v = F.linear(xn, w, b).chunk(3, dim=-1)
        return lambda: norm_q(q), lambda: norm_k(k), lambda: v
    return lambda: norm_q(q_(xn)), lambda: norm_k(k_(xn)), lambda: v_(xn)


def self_attn_x(attn, xn, seq_lens, grid_sizes, freqs, block_mask, kv_cache, current_start, cache_start):
    world, full = ulysses.STATE["world"], ulysses.STATE["full_len"]
    o_ = attn._sp_real[3]
    b, ls, _ = xn.shape
    n, d = attn._sp_heads, attn.head_dim
    q_fn, k_fn, v_fn = _project(attn, xn)
    if OPTS["overlap"]:
        kv = _send(torch.stack([k_fn(), v_fn()]).view(2, b, ls, n, d), world)
        kv_out = torch.empty_like(kv)
        kv_work = dist.all_to_all_single(kv_out, kv, async_op=True)
        q = _send(q_fn().view(1, b, ls, n, d), world)
        q_out = torch.empty_like(q)
        q_work = dist.all_to_all_single(q_out, q, async_op=True)
        kv_work.wait()
        q_work.wait()
        qkv = torch.cat([_recv(q_out, world), _recv(kv_out, world)], dim=0)
    else:
        qkv = torch.stack([q_fn(), k_fn(), v_fn()]).view(3, b, ls, n, d)
        qkv = ulysses.seq_to_head(qkv, world)
    if ulysses.STATE["pad"]:
        qkv = qkv[:, :, :full].contiguous()
    attn._sp_buf[:] = list(qkv)
    y = ulysses._attn_forward(attn, qkv[0].flatten(2), seq_lens, grid_sizes, freqs, block_mask=block_mask,
                              kv_cache=kv_cache, current_start=current_start, cache_start=cache_start)
    attn._sp_buf.clear()
    y = y.view(b, full, attn.num_heads, attn.head_dim)
    if ulysses.STATE["pad"]:
        y = F.pad(y, (0, 0, 0, 0, 0, ulysses.STATE["pad"]))
    return o_(ulysses.head_to_seq(y, world).flatten(2))


def install(qkv, overlap):
    OPTS.update(qkv=qkv, overlap=overlap)
    ulysses._self_attn = self_attn_x
    if qkv:
        shard = ulysses.shard_model

        def shard_and_fuse(model):
            shard(model)
            for block in model.blocks:
                fuse_qkv(block.self_attn)

        ulysses.shard_model = shard_and_fuse
