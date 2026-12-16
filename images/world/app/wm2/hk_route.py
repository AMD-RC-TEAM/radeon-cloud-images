"""hk-dsl 0.9.24 kernels in Iris, with counters per call site.

install_sdpa(): hk.ops.sdpa.patch() swaps F.scaled_dot_product_attention for hk's drop-in, so the DiT's
self-attention (_sdpa_varlen_attention, no mask), its cross-attention (masked when k_lens < Lk, falls back)
and the FantasyDecoder's grouped_query_attention all reach it. hk.ops.sdpa.STATS counts process-wide; the
wrappers here split its kernel/fallback deltas by site.

install_linear(bias): F.linear -> hk's GEMM through hk.integration.sglang_diffusion._hk_linear (bf16,
M >= MIN_M, each shape timed once against the engine and pinned under HK_CACHE_DIR). bias=False leaves every
biased projection to the engine, which is all of the DiT's.
"""
import torch
import torch.nn.functional as F

from abot_world.iris.fantasydecoder import model as decoder_model
from abot_world.iris.wan.modules import causal_model

_attention_orig = causal_model.attention
_decoder_orig = decoder_model.grouped_query_attention
_linear_orig = F.linear
_SHAPE_CAP = 16

sdpa_counters = {}
linear_counters = {}
# _hk_linear times a new shape against F.linear, which is this module's wrapper by then: without the
# guard that re-enters _decide and waits forever on its own decisions-file lock.
_busy = []


def _site_wrapper(orig, site_of):
    from hk.ops import sdpa

    def wrapper(*args, **kwargs):
        site = site_of(args, kwargs)
        k0, f0 = sdpa.STATS["kernel"], sdpa.STATS["fallback"]
        out = orig(*args, **kwargs)
        sdpa_counters[f"{site}_kernel"] += sdpa.STATS["kernel"] - k0
        sdpa_counters[f"{site}_fallback"] += sdpa.STATS["fallback"] - f0
        shape = [list(args[0].shape), list(args[1].shape)]
        seen = sdpa_counters["shapes"][site]
        if shape not in seen and len(seen) < _SHAPE_CAP:
            seen.append(shape)
        return out

    return wrapper


def install_sdpa():
    from hk.ops import sdpa
    sdpa.reset_stats()
    sdpa.patch()
    sdpa_counters.clear()
    for site in ("self", "cross", "decoder"):
        sdpa_counters.update({f"{site}_kernel": 0, f"{site}_fallback": 0})
    sdpa_counters["shapes"] = {"self": [], "cross": [], "decoder": []}
    causal_model.attention = _site_wrapper(
        _attention_orig, lambda a, kw: "self" if len(a) == 3 and not kw else "cross")
    decoder_model.grouped_query_attention = _site_wrapper(_decoder_orig, lambda a, kw: "decoder")
    return sdpa_counters


def sdpa_report():
    """Process-wide hk.ops.sdpa counters and fallback reasons, JSON-ready."""
    from hk.ops import sdpa
    return dict(stats=dict(sdpa.STATS), k3_shapes={str(k): v for k, v in sdpa.K3_SHAPES.items()},
                fallbacks={str(k): v for k, v in sdpa.FALLBACKS.items()})


def install_linear(bias=False):
    from hk.integration import sglang_diffusion as sgld
    sgld.LINEAR_BIAS = bias
    linear_counters.clear()
    linear_counters.update(hk=0, engine=0, skipped_bias=0, ineligible=0)

    def linear(x, weight, b=None):
        if _busy:
            return _linear_orig(x, weight, b)
        if b is not None and not bias:
            linear_counters["skipped_bias"] += 1
            return _linear_orig(x, weight, b)
        _busy.append(True)
        try:
            y = sgld._hk_linear(x, weight, b)
        finally:
            _busy.pop()
        if y is not None:
            linear_counters["hk"] += 1
            return y
        key = (sgld._bucket(x.numel() // x.shape[-1]), weight.shape[0], x.shape[-1], b is not None)
        decided_engine = key in sgld.DECISIONS and not sgld.DECISIONS[key][0]
        linear_counters["engine" if decided_engine else "ineligible"] += 1
        return _linear_orig(x, weight, b)

    F.linear = linear
    return linear_counters


def linear_report():
    from hk.integration import sglang_diffusion as sgld
    return {",".join(map(str, k)): v[1] for k, v in sgld.DECISIONS.items()}


def uninstall():
    causal_model.attention = _attention_orig
    decoder_model.grouped_query_attention = _decoder_orig
    F.linear = _linear_orig
    try:
        from hk.ops import sdpa
        sdpa.unpatch()
    except ImportError:
        pass
