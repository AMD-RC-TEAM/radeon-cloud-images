"""wm6.pin for wm7.ulysses_x's fused q/k/v projection (n 9216, k 3072) alone.

  HK_CACHE_DIR=/cache/hk python -m wm7.pin --min-m 512

start.sh runs it once when WM7_QKV=1, on top of the image's decisions and before the per-rank copies: the ranks
only read pinned decisions, and an unpinned shape stays on the engine.
"""
from wm6 import pin

pin.SHAPES = ((9216, 3072),)

if __name__ == "__main__":
    pin.main()
