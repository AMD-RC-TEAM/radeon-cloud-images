"""The Iris DiT on every rank, split by Ulysses sequence parallelism (wm6), driven by commands from rank 0.

Every rank runs the same calls in the same order with the same seed, so the noise and the scheduler's random draws
agree across ranks without being sent. Rank 0 alone hands latents to the decoder. Commands travel over a gloo
group with a long timeout: between worlds the other ranks wait in a broadcast, which NCCL's watchdog would kill.
"""
import datetime
import io
import os
import tempfile

import torch
import torch.distributed as dist


class Engine:
    def __init__(self, rank, world):
        from world_app import routes, tuning
        from abot_world.iris.utils import inference_loader

        self.rank, self.world = rank, world
        self.config = tuning.config(os.environ)
        routes.install()
        tuning.install_rank(os.environ, world)
        if world > 1:
            from wm6 import ulysses
            ulysses.install(rank, world)
        with torch.inference_mode():
            pipeline, config, device = inference_loader.load_streaming_model(self.config)
        if world > 1:
            ulysses.shard_model(pipeline.generator.model)
        self.pipeline, self.device = pipeline, device
        self.fpb = int(config.num_frame_per_block)
        _, _, self.channels, self.lat_h, self.lat_w = config.image_or_video_shape
        self.h, self.w = self.lat_h * 16, self.lat_w * 16
        self.refs = tempfile.mkdtemp(prefix="world-refs-")   # empty: every reference slot masked
        self.frame_path = os.path.join(tempfile.gettempdir(), f"world-first-frame-r{rank}.png")
        self.noise = None
        self.global_prompt = self.local = ""

    @torch.inference_mode()
    def start(self, seed, global_prompt, png):
        from abot_world.iris.utils.misc import set_seed
        from PIL import Image

        Image.open(io.BytesIO(png)).convert("RGB").save(self.frame_path)
        set_seed(seed)
        p = self.pipeline
        p.reset_stream(1, torch.bfloat16, self.device)
        p.set_condition_text(global_prompt, "")
        p.set_ref_latent_mask_from_exists_paths(self.refs, self.device)
        p.set_first_frame_latent(self.frame_path, self.h, self.w, self.device)
        self.noise = torch.randn([1, self.fpb, self.channels, self.lat_h, self.lat_w], device=self.device,
                                 dtype=torch.bfloat16)
        self.global_prompt, self.local, self.block = global_prompt, "", 0

    @torch.inference_mode()
    def embed(self, local):
        """Rank 0: the text rows for a changed local prompt, or None. Iris's own update path (encode_local) runs
        UMT5 on the CPU, on every rank at once; its first-prompt path runs it on the GPU, so rank 0 takes that one
        and the others get the rows."""
        if local == self.local:
            return None
        return self.pipeline._inference_text.prepare(self.global_prompt, [local])[local]

    @torch.inference_mode()
    def step(self, keys, local, rows=None):
        p = self.pipeline
        if self.block:
            p.set_first_frame_latent(None, self.h, self.w, self.device)
        if rows is not None:
            p.set_prompt_embeddings(rows, self.device)
            self.local = local
        p.set_act(dict.fromkeys(keys, True), height=self.h, width=self.w, num_frames=self.fpb, device=self.device)
        latent = p.generate_next_block(self.noise)
        self.noise = torch.randn_like(self.noise)
        self.block += 1
        return latent


class Ranks:
    """torch.distributed for the engine: NCCL for Ulysses' tensors, gloo for rank 0's commands."""

    def __init__(self):
        self.rank = int(os.environ.get("RANK", 0))
        self.world = int(os.environ.get("WORLD_SIZE", 1))
        torch.cuda.set_device(self.rank)
        self.gloo = None
        if self.world > 1:
            dist.init_process_group("nccl", device_id=torch.device("cuda", self.rank))
            self.gloo = dist.new_group(backend="gloo", timeout=datetime.timedelta(days=365))

    def send(self, cmd):
        if self.gloo is not None:
            dist.broadcast_object_list([cmd], src=0, group=self.gloo)

    def receive(self):
        box = [None]
        dist.broadcast_object_list(box, src=0, group=self.gloo)
        return box[0]


def follow(ranks, engine):
    """Ranks 1..N-1: run rank 0's commands until it says stop."""
    while True:
        cmd = ranks.receive()
        if cmd[0] == "start":
            engine.start(*cmd[1:])
        elif cmd[0] == "step":
            engine.step(*cmd[1:])
        elif cmd[0] == "stop":
            return
