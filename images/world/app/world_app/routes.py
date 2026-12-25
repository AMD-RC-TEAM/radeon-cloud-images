"""wm6's fastest settings: hk attention and GEMMs (--attn hk --linear hk-bias), its shape floor, the window-key cache.

ABOT_KWIN_CACHE is read by the patched causal_model.py (the image applies kwin.patch); WM6_HK_MIN_M lowers hk's GEMM
row floor on the DiT ranks so the sequence shards' projections use the shapes start.sh pins. The decoder keeps
hk's default floor, as wm6's decode process did.
"""
import os


def install(decode_only=False):
    from wm2 import hk_route
    hk_route.install_sdpa()
    hk_route.install_linear(bias=True)
    min_m = os.environ.get("WM6_HK_MIN_M")
    if min_m and not decode_only:
        from hk.integration import sglang_diffusion as sgld
        sgld.MIN_M = int(min_m)
