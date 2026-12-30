"""Time and pin hk's GEMM against the engine for the DiT projections at the token-shard sizes SP runs.

  HK_CACHE_DIR=/work/hkcache/pin python -m wm6.pin --min-m 512

One process (no ranks), cuda:0, so hk's _decide times each shape once and pins it in HK_CACHE_DIR; SP ranks
then read the pinned table (they never time). Rows: 2640/P per steady block, 2160/P for the first block's
prefix (with reference tokens), for P = 2 and 4.
"""
import argparse

import torch

ROWS = (1320, 1080, 660, 540)
# (n, k) of the Iris DiT's biased projections: q/k/v/o and cross-attention q/o, FFN up, FFN down.
SHAPES = ((3072, 3072), (14336, 3072), (3072, 14336))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-m", type=int, default=512)
    a = ap.parse_args(argv)
    from hk.integration import sglang_diffusion as sgld

    sgld.MIN_M = a.min_m
    sgld.LINEAR_BIAS = True
    torch.manual_seed(0)
    with torch.inference_mode():
        for m in ROWS:
            for n, k in SHAPES:
                x = torch.randn(m, k, device="cuda", dtype=torch.bfloat16)
                w = torch.randn(n, k, device="cuda", dtype=torch.bfloat16) / k ** 0.5
                b = torch.randn(n, device="cuda", dtype=torch.bfloat16)
                sgld._hk_linear(x, w, b)
                key = (sgld._bucket(m), n, k, True)
                print(f"M={m} bucket={key[0]} N={n} K={k}: {sgld.DECISIONS.get(key, ('-', 'not eligible'))[1]}",
                      flush=True)
    print("pinned in", sgld.decisions_file())


if __name__ == "__main__":
    main()
