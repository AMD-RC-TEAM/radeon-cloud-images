"""wm7's faster settings (its B124: 17 FPS on 4 DiT cards + 1 decode card), each off unless its variable says so.
video-factory-backend's deploy/apps/world.yaml turns them on; unsetting them goes back to wm6's settings.

  WORLD_DENOISING_STEPS=1000,667,333  Iris's denoising_step_list (wm7 B2; changes the picture)
  WORLD_VAE_TYPE=taew2_2              Iris's vae_type, the weights' taew2_2.pth (wm7 B4; changes the picture)
  WM7_SKIP_CTX=1        drop each block's context forward (B1, wm7.variants; changes the picture)
  WM7_NOSYNC=1          the KV cache's index reads answered on the host (A5a, wm7.nosync and the image's nosync.patch)
  WM7_A2A_OVERLAP=1     Ulysses' all-to-all overlapped with the q/k/v GEMMs (A6, wm7.ulysses_x)
  WM7_QKV=1             one fused q/k/v GEMM (A7, wm7.ulysses_x); start.sh pins its shape for hk first
  WM7_ADAPTER_CACHE=1   the action adapter once per block (A8, wm7.adapter_cache)
  WM7_DECODE_SCRUB=1    the decode child drops the rank environment, so hk times the decoder's GEMMs (A1)
  WM7_DECODE_HKDIR=DIR  the decode child's own HK_CACHE_DIR (A1)
"""
import os
import tempfile

CONFIG = "configs/iris/model_inference.yaml"
SCRUB_ENV = ("RANK", "WORLD_SIZE", "LOCAL_RANK", "LOCAL_WORLD_SIZE", "GROUP_RANK", "MASTER_ADDR", "MASTER_PORT")


def on(env, name):
    return env.get(name, "0") == "1"


def overrides(env):
    out = {}
    steps = env.get("WORLD_DENOISING_STEPS", "").strip()
    if steps:
        out["denoising_step_list"] = [int(s) for s in steps.split(",")]
    vae = env.get("WORLD_VAE_TYPE", "").strip()
    if vae:
        out["vae_type"] = vae
    return out


def config(env, base=CONFIG, out_dir=None):
    """Iris's config path: the stock one, or (as wm2's iris_bench did) a copy of it with overrides(env) merged in."""
    over = overrides(env)
    if not over:
        return base
    from omegaconf import OmegaConf
    fd, path = tempfile.mkstemp(prefix="world-iris-", suffix=".yaml", dir=out_dir)
    os.close(fd)
    OmegaConf.save(OmegaConf.merge(OmegaConf.load(base), OmegaConf.create(over)), path)
    return path


def hooks(env, world):
    """The wm7 modules a DiT rank installs, in order."""
    out = []
    if world > 1 and (on(env, "WM7_QKV") or on(env, "WM7_A2A_OVERLAP")):
        out.append("ulysses_x")
    for name, flag in (("variants", "WM7_SKIP_CTX"), ("nosync", "WM7_NOSYNC"), ("adapter_cache", "WM7_ADAPTER_CACHE")):
        if on(env, flag):
            out.append(name)
    return out


def install_rank(env, world):
    """Before wm6.ulysses.install and the model load, as wm7's bench did."""
    names = hooks(env, world)
    if "ulysses_x" in names:
        from wm7 import ulysses_x
        ulysses_x.install(qkv=on(env, "WM7_QKV"), overlap=on(env, "WM7_A2A_OVERLAP"))
    if "variants" in names:
        from abot_world.iris.pipeline.causal_inference import CausalInferencePipeline
        from wm7 import variants
        variants.install(CausalInferencePipeline)
    if "nosync" in names:
        from wm7 import nosync
        nosync.install()
    if "adapter_cache" in names:
        from abot_world.iris.wan.modules.causal_model import CausalWanModel
        from wm7 import adapter_cache
        adapter_cache.install(CausalWanModel)


def decode_env(env):
    """The decode child's environment, before hk is imported: spawned by rank 0, it inherits RANK and WORLD_SIZE, and
    hk's linear takes WORLD_SIZE > 1 for "pinned decisions only", so the decoder's GEMM shapes (pinned by nobody)
    stayed on the engine."""
    if on(env, "WM7_DECODE_SCRUB"):
        for k in SCRUB_ENV:
            env.pop(k, None)
    hkdir = env.get("WM7_DECODE_HKDIR")
    if hkdir:
        env["HK_CACHE_DIR"] = hkdir
        os.makedirs(hkdir, exist_ok=True)
