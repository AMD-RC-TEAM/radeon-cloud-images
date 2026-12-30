"""Ulysses sequence parallelism for the Iris DiT over torch.distributed ranks.

Every rank keeps one contiguous token shard through all 30 blocks (modulation, cross-attention and FFN are
per token). Self-attention swaps the shard for a head slice with one all-to-all, so ABot's own RoPE, KV-cache
and attention code runs unchanged on num_heads/P heads over the full sequence, then swaps back before the
output projection. The last block all-gathers the sequence for the head and unpatchify, which every rank runs
redundantly (cheap), so the scheduler and the KV cache bookkeeping stay identical across ranks.
"""
import torch
import torch.distributed as dist
import torch.nn.functional as F

from abot_world.iris.pipeline.causal_inference import CausalInferencePipeline
from abot_world.iris.wan.modules import causal_model

STATE = dict(world=1, rank=0, full_len=0, pad=0, e_src=None, e_tok=None)
_attn_forward = causal_model.CausalWanSelfAttention.forward
_init_kv = CausalInferencePipeline._initialize_kv_cache


def _a2a(x):
    out = torch.empty_like(x)
    dist.all_to_all_single(out, x)
    return out


def seq_to_head(qkv, world):
    """[3, B, Ls, n, d] token shard -> [3, B, world*Ls, n/world, d] head slice."""
    t, b, ls, n, d = qkv.shape
    x = _a2a(qkv.view(t, b, ls, world, n // world, d).permute(3, 0, 1, 2, 4, 5).contiguous())
    return x.permute(1, 2, 0, 3, 4, 5).reshape(t, b, world * ls, n // world, d)


def head_to_seq(y, world):
    """[B, world*Ls, h, d] head slice -> [B, Ls, world*h, d] token shard."""
    b, l, h, d = y.shape
    x = _a2a(y.view(b, world, l // world, h, d).permute(1, 0, 2, 3, 4).contiguous())
    return x.permute(1, 2, 0, 3, 4).reshape(b, l // world, world * h, d)


def _shard_e(e, ls, s0):
    """Token-level modulation rows for this rank's shard; e is shared by all 30 blocks of one call."""
    if e is STATE["e_src"]:
        return STATE["e_tok"]
    full = STATE["full_len"]
    idx = torch.arange(s0, s0 + ls, device=e.device).clamp_(max=full - 1)
    if e.shape[1] != full:
        idx = idx // (full // e.shape[1])
    STATE["e_src"], STATE["e_tok"] = e, e.index_select(1, idx)
    return STATE["e_tok"]


def _self_attn(attn, xn, seq_lens, grid_sizes, freqs, block_mask, kv_cache, current_start, cache_start):
    world, full = STATE["world"], STATE["full_len"]
    q_, k_, v_, o_, norm_q, norm_k = attn._sp_real
    b, ls, _ = xn.shape
    qkv = torch.stack([norm_q(q_(xn)), norm_k(k_(xn)), v_(xn)]).view(3, b, ls, attn._sp_heads, attn.head_dim)
    qkv = seq_to_head(qkv, world)
    if STATE["pad"]:
        qkv = qkv[:, :, :full].contiguous()
    attn._sp_buf[:] = list(qkv)
    y = _attn_forward(attn, qkv[0].flatten(2), seq_lens, grid_sizes, freqs, block_mask=block_mask,
                      kv_cache=kv_cache, current_start=current_start, cache_start=cache_start)
    attn._sp_buf.clear()
    y = y.view(b, full, attn.num_heads, attn.head_dim)
    if STATE["pad"]:
        y = F.pad(y, (0, 0, 0, 0, 0, STATE["pad"]))
    return o_(head_to_seq(y, world).flatten(2))


def _block_forward(self, x, e, seq_lens, grid_sizes, freqs, context, context_lens, block_mask=None,
                   kv_cache=None, crossattn_cache=None, current_start=0, cache_start=None):
    world, rank = STATE["world"], STATE["rank"]
    if self._sp_idx == 0:
        full = x.shape[1]
        STATE.update(full_len=full, pad=-full % world, e_src=None, e_tok=None)
        if STATE["pad"]:
            x = F.pad(x, (0, 0, 0, STATE["pad"]))
        ls = x.shape[1] // world
        x = x[:, rank * ls:(rank + 1) * ls]
    ls = x.shape[1]
    s0 = rank * ls
    e = (self.modulation.unsqueeze(0) + _shard_e(e, ls, s0)).chunk(6, dim=2)
    e = [t.squeeze(2) for t in e]

    y = _self_attn(self.self_attn, self.norm1(x) * (1 + e[1]) + e[0], seq_lens, grid_sizes, freqs,
                   block_mask, kv_cache, current_start, cache_start)
    x = x + y * e[2]
    prefix = int(getattr(self.self_attn, "_query_ref_token_len", 0) or 0) if kv_cache is not None else 0
    lp = min(max(prefix - s0, 0), ls)
    residual = self.cross_attn(self.norm3(x[:, lp:]), context, context_lens, crossattn_cache=crossattn_cache)
    x = torch.cat([x[:, :lp], x[:, lp:] + residual], dim=1) if lp else x + residual
    y = self.ffn(self.norm2(x) * (1 + e[4]) + e[3])
    x = x + y * e[5]

    if self._sp_last:
        out = x.new_empty((world,) + tuple(x.shape))
        dist.all_gather_into_tensor(out, x.contiguous())
        x = out.permute(1, 0, 2, 3).reshape(x.shape[0], world * ls, x.shape[2])[:, :STATE["full_len"]]
    return x


def _init_kv_sliced(self, batch_size, dtype, device, extra_tokens=0):
    _init_kv(self, batch_size, dtype, device, extra_tokens=extra_tokens)
    world, rank = STATE["world"], STATE["rank"]
    for cache in self.kv_cache1:
        for name in ("k", "v"):
            h = cache[name].shape[2] // world
            cache[name] = cache[name][:, :, rank * h:(rank + 1) * h].contiguous()


def _shadow(attn):
    """Hide q/k/v/o and the qk norms behind pass-throughs that hand ABot's forward the exchanged tensors."""
    real = (attn.q, attn.k, attn.v, attn.o, attn.norm_q, attn.norm_k)
    object.__setattr__(attn, "_sp_real", real)
    object.__setattr__(attn, "_sp_buf", [])
    object.__setattr__(attn, "_sp_heads", attn.num_heads)
    buf = attn._sp_buf
    for name, fn in (("q", lambda _: buf[0]), ("k", lambda _: buf[1]), ("v", lambda _: buf[2]),
                     ("o", lambda t: t), ("norm_q", lambda t: t), ("norm_k", lambda t: t)):
        object.__setattr__(attn, name, fn)
    attn.num_heads //= STATE["world"]


def install(rank, world):
    STATE.update(rank=rank, world=world)
    causal_model.CausalWanAttentionBlock.forward = _block_forward
    CausalInferencePipeline._initialize_kv_cache = _init_kv_sliced


def shard_model(model):
    """Call once after loading: 24 heads must split evenly."""
    world = STATE["world"]
    blocks = model.blocks
    for i, block in enumerate(blocks):
        if block.self_attn.num_heads % world:
            raise ValueError(f"{block.self_attn.num_heads} heads do not split over {world} ranks")
        block._sp_idx, block._sp_last = i, i == len(blocks) - 1
        _shadow(block.self_attn)
