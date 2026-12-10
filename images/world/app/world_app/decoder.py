"""Decode and encode on their own GPU in a child process (wm6's decode_proc): latents go over a CPU queue, clip
paths come back.

The DiT ranks never wait for it: submit() returns at once, a reader thread hands each block's result to on_frames
in order. Its own process keeps decoding deterministic (wm6: the thread version was not) and the frames and H.264
encoding off rank 0's GIL, which the DiT's kernel launches need. In the child, encoding runs on a thread of its own
so the next block decodes meanwhile. After a final flush the child resets the decoder's streaming state for the
next world.
"""
import logging
import os
import queue
import threading
import time
import traceback
import types

import torch
import torch.multiprocessing as mp

log = logging.getLogger("world")


def _worker(config_path, device, out_fps, clip_fps, inq, outq):
    try:
        from world_app import routes, tuning
        tuning.decode_env(os.environ)
        torch.cuda.set_device(device)
        # One process after the scrub: hk times the decoder's shapes, with the ranks' floor as wm7's child had.
        routes.install(decode_only=not tuning.on(os.environ, "WM7_DECODE_SCRUB"))
        from abot_world.iris.config import load_iris_config
        from abot_world.iris.pipeline.causal_inference import CausalInferencePipeline
        from abot_world.iris.utils.wan_wrapper import create_vae_from_config

        encq = queue.Queue(maxsize=2)
        threading.Thread(target=_encode, args=(out_fps, clip_fps, encq, outq), daemon=True).start()
        with torch.inference_mode():
            vae = create_vae_from_config(load_iris_config(config_path)).to(dtype=torch.bfloat16).to(device=device)
            if hasattr(vae, "eval"):
                vae.eval()
            host = types.SimpleNamespace(vae=vae, _stream_block_decode_times=[])
            decode = CausalInferencePipeline.decode_block_and_write
            outq.put(("ready",))
            while True:
                item = inq.get()
                if item is None:
                    return
                tag, block, latent, final, directory = item
                sink = _Keep()
                t = time.monotonic()
                lat = latent.to(device) if latent is not None else None
                decode(host, lat, sink, final=final)
                torch.cuda.synchronize(device)
                encq.put((tag, block, sink.frames, final, directory, time.monotonic() - t))
                if final:
                    if hasattr(vae, "reset_streaming_state"):
                        vae.reset_streaming_state()
                    if hasattr(getattr(vae, "model", None), "clear_cache"):
                        vae.model.clear_cache()
    except BaseException:
        outq.put(("error", traceback.format_exc()))


def _encode(out_fps, clip_fps, encq, outq):
    from world_app.media import WorldMedia
    worlds = {}
    try:
        while True:
            tag, block, frames, final, directory, decoded = encq.get()
            t = time.monotonic()
            clip = video = None
            if directory:
                media = worlds.get(tag) or worlds.setdefault(tag, WorldMedia(directory, out_fps, clip_fps))
                clip = media.clip(frames) if frames else None
                media.append(frames)
                if final:
                    video = media.close()
                    del worlds[tag]
            outq.put(("done", tag, block, len(frames), clip, video, decoded, time.monotonic() - t))
    except BaseException:
        outq.put(("error", traceback.format_exc()))


class _Keep:
    def __init__(self):
        self.frames = []

    def append_data(self, frame):
        self.frames.append(frame)


class Decoder:
    def __init__(self, config_path, device, out_fps, clip_fps, on_frames, on_error):
        ctx = mp.get_context("spawn")
        self._in, self._out = ctx.Queue(), ctx.Queue()
        self._proc = ctx.Process(target=_worker, args=(config_path, str(device), out_fps, clip_fps, self._in,
                                                       self._out), daemon=True)
        self._proc.start()
        msg = self._out.get()
        if msg[0] != "ready":
            raise RuntimeError(f"decoder failed to start:\n{msg[1]}")
        self.on_frames, self.on_error = on_frames, on_error
        threading.Thread(target=self._read, daemon=True, name="decoder-reader").start()

    def submit(self, tag, block, latent, directory=None):
        """directory: where the world's clips and video go; None decodes and drops the frames (warmup)."""
        self._in.put((tag, block, latent.detach().to("cpu"), False, directory))

    def flush(self, tag, directory=None):
        self._in.put((tag, -1, None, True, directory))

    def _read(self):
        while True:
            msg = self._out.get()
            if msg[0] == "error":
                self.on_error(msg[1])
                return
            _, tag, block, n, clip, video, decoded, encoded = msg
            log.info("block %d decode %.2fs encode %.2fs", block, decoded, encoded)
            try:
                self.on_frames(tag, block, n, clip, video)
            except BaseException:
                self.on_error(traceback.format_exc())
