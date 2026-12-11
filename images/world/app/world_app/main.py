"""torchrun entry: ranks 0..N-1 hold the sequence-parallel DiT; rank 0 also serves HTTP and drives the decoder.

  torchrun --nproc-per-node 4 -m world_app.main          (run from /opt/abot-world: Iris's paths are relative)

Environment: WORLD_DECODE_DEVICE (default cuda:<N>), WORLD_MAX_SECONDS, WORLD_AHEAD, WORLD_IDLE_SECONDS,
WORLD_SESSION_SECONDS, WORLD_CLIP_FPS, CF_APP_KEY, PORT; wm7's settings in world_app.tuning.
A failure on the GPUs ends the process; the Deployment restarts it.
"""
import logging
import os
import sys
import threading
import time
import traceback

import numpy as np


def _fatal(msg):
    logging.getLogger("world").error("fatal: %s", msg)
    sys.stderr.flush()
    os._exit(1)


def _warm(ranks, engine, decoder):
    """One short world before the first user's: hk compiles and times its kernels for every block shape."""
    from PIL import Image
    import io
    buf = io.BytesIO()
    Image.fromarray(np.full((engine.h, engine.w, 3), 128, np.uint8)).save(buf, "PNG")
    cmd = ("start", 1, "A quiet meadow under a gray sky.", buf.getvalue())
    ranks.send(cmd)
    engine.start(*cmd[1:])
    for b, keys in enumerate((("W",), ("W", "J"), ())):
        ranks.send(("step", keys, ""))
        decoder.submit("warmup", b, engine.step(keys, ""))
    decoder.flush("warmup")


def _schedule(hub, ranks, engine, decoder):
    log = logging.getLogger("world")
    try:
        _warm(ranks, engine, decoder)
        hub.set_ready()
        logging.getLogger("world").info("ready")
        while True:
            job = hub.next_job()
            if job is None:
                continue
            if job[0] == "start":
                t = time.monotonic()
                ranks.send(("start",) + job[2:])
                engine.start(*job[2:])
                log.info("start %.2fs", time.monotonic() - t)
            elif job[0] == "step":
                _, wid, block, keys, local = job
                t = time.monotonic()
                rows = engine.embed(local)
                text = time.monotonic() - t
                ranks.send(("step", keys, local, rows))
                latent = engine.step(keys, local, rows)
                log.info("block %d text %.2fs dit %.2fs", block, text, time.monotonic() - t - text)
                decoder.submit(wid, block, latent, os.path.join(hub.cfg.root, wid))
            elif job[0] == "flush":
                decoder.flush(job[1], os.path.join(hub.cfg.root, job[1]))
    except BaseException:
        _fatal(traceback.format_exc())


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    rank = int(os.environ.get("RANK", 0))
    world = int(os.environ.get("WORLD_SIZE", 1))
    if os.environ.get("HK_CACHE_DIR") and world > 1:
        os.environ["HK_CACHE_DIR"] = f"{os.environ['HK_CACHE_DIR']}/rank{rank}"

    from world_app.engine import Engine, Ranks, follow
    ranks = Ranks()
    engine = Engine(rank, world)
    if rank:
        follow(ranks, engine)
        return

    import uvicorn
    from world_app import server, sessions
    from world_app.decoder import Decoder
    from world_app.signing import Verifier

    cfg = sessions.from_env(os.environ)
    sessions.clean_root(cfg.root)
    hub = sessions.Hub(cfg)
    decoder = Decoder(engine.config, os.environ.get("WORLD_DECODE_DEVICE", f"cuda:{world}"), cfg.out_fps, cfg.clip_fps,
                      hub.on_frames, lambda tb: _fatal("decoder: " + tb))
    threading.Thread(target=_schedule, args=(hub, ranks, engine, decoder), daemon=True, name="scheduler").start()

    key = os.environ.get("CF_APP_KEY", "")
    if not key:
        logging.getLogger("world").warning("CF_APP_KEY is not set: calls are not checked")
    app = server.build(hub, Verifier(key))
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 7860)), access_log=False,
                log_level="warning", timeout_graceful_shutdown=5)
    _fatal("http server stopped")


if __name__ == "__main__":
    main()
