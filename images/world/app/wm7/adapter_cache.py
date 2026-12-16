"""act_control_adapter once per block (WM7_ADAPTER_CACHE=1).

CausalWanModel._apply_control_adapters runs the SimpleAdapter convs (rocBLAS via MIOpen, ~115 ms a block on every
DiT rank) on act_context in every forward. The pipeline hands the same act_context tensor to all denoising and
context forwards of a block, so the adapter output is kept per model and reused while the tensor is the same object
with the same version counter (weak reference: a new block's tensor, or an in-place write, recomputes).
Inference-mode tensors have no version counter; for them only identity is checked (causal_inference assigns a new
act_context tensor when it changes the action, it never writes one in place).
"""
import weakref

import torch

STATS = dict(hit=0, miss=0)
_INSTALLED = []


def install(model_cls) -> None:
    if model_cls in _INSTALLED:
        return
    _INSTALLED.append(model_cls)
    orig = model_cls._apply_control_adapters

    def _apply_control_adapters(self, x, act_context=None, act_context_scale=1.0):
        adapter = getattr(self, "act_control_adapter", None)
        if act_context is None or adapter is None:
            return orig(self, x, act_context=act_context, act_context_scale=act_context_scale)
        version = None if act_context.is_inference() else act_context._version
        key = (version, act_context.data_ptr(), tuple(act_context.shape))
        cached = self.__dict__.get("_wm7_adapter")
        if cached is not None and cached[0]() is act_context and cached[1] == key:
            STATS["hit"] += 1
            y_action = cached[2]
        else:
            STATS["miss"] += 1
            y_action = [adapter(u.unsqueeze(0)) for u in act_context]
            self.__dict__["_wm7_adapter"] = (weakref.ref(act_context), key, y_action)
        x_new = []
        for u, v in zip(x, y_action):
            offset = u.shape[2] - v.shape[2]
            if offset > 0:
                u = torch.cat([u[:, :, :offset], u[:, :, offset:] + v * act_context_scale], dim=2)
            else:
                u = u + v * act_context_scale
            x_new.append(u)
        return x_new, y_action

    model_cls._apply_control_adapters = _apply_control_adapters
