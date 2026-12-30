"""Host-sync removal for the DiT (WM7_NOSYNC=1).

causal_model's self-attention reads kv_cache["global_end_index"/"local_end_index"].item() several times per
layer per forward and writes them back with fill_(python int). The index tensors are swapped for IndexTensor,
which remembers the last value written by fill_ / zero_ and answers item() from it without touching the GPU;
any other in-place write forgets the value, so item() falls back to the real (syncing) read. The swap happens
right after the pipeline builds its KV caches (wm6.ulysses' sliced variant calls the same original).
attention.py's full-length check and causal_model's grid sizes are nosync.patch (applied by the image, a no-op
unless WM7_NOSYNC=1). Only fill_ writes these indices in ABot-World bb5303eb; recheck when ABot changes.
"""
import torch

STATS = dict(cached=0, fallback=0)


class IndexTensor(torch.Tensor):
    _wm7_v = None

    def item(self):
        if self._wm7_v is not None:
            STATS["cached"] += 1
            return self._wm7_v
        STATS["fallback"] += 1
        return super().item()

    def fill_(self, value):
        out = super().fill_(value)
        self._wm7_v = int(value) if isinstance(value, int) else None
        return out

    def zero_(self):
        out = super().zero_()
        self._wm7_v = 0
        return out

    def copy_(self, *a, **kw):
        self._wm7_v = None
        return super().copy_(*a, **kw)

    def __setitem__(self, key, value):
        self._wm7_v = None
        return super().__setitem__(key, value)


def as_index(t):
    if isinstance(t, IndexTensor):
        return t
    if t.numel() != 1:
        raise ValueError("IndexTensor holds one value")
    out = t.as_subclass(IndexTensor)
    out._wm7_v = None
    return out


def shadow_caches(caches):
    for cache in caches:
        for name in ("global_end_index", "local_end_index"):
            if name in cache:
                cache[name] = as_index(cache[name])
                cache[name]._wm7_v = int(torch.Tensor.item(cache[name]))


def install():
    from abot_world.iris.pipeline.causal_inference import CausalInferencePipeline
    from wm6 import ulysses
    real = ulysses._init_kv

    def init_kv(self, *a, **kw):
        real(self, *a, **kw)
        shadow_caches(self.kv_cache1)

    ulysses._init_kv = init_kv
    if CausalInferencePipeline._initialize_kv_cache is real:
        CausalInferencePipeline._initialize_kv_cache = init_kv
