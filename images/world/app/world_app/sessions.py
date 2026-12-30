"""Worlds and the order of GPU work: one world at a time, generation paced by what the page has fetched.

HTTP threads create a world, post prompts and wait for segments; the scheduler thread asks next_job() for the
engine's next command; the decoder's reader thread hands back frames with on_frames(). A segment is what one
block decodes to (12 frames). Generation runs at most AHEAD segments ahead of the page, so a prompt reaches the
picture a few seconds after it is posted, and a paused page stops the GPUs instead of filling memory.
"""
import logging
import os
import secrets
import shutil
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from world_app.motion import Steering

log = logging.getLogger("world")

class Busy(Exception):
    """Another world holds the GPUs."""


class NotFound(Exception):
    pass


@dataclass
class Config:
    out_fps: float = 16.0
    frames_per_block: int = 12
    max_seconds: float = 60.0
    ahead: int = 3
    idle_seconds: float = 90.0
    session_seconds: float = 60.0   # wall clock from reserve, paused or not
    keep_seconds: float = 1800.0
    wait_seconds: float = 60.0
    fps: float = 7.5             # what the page shows until a world has measured it
    clip_fps: float = 7.5        # the rate a clip plays at on the page (media.py), so what it holds plays out
    lag_seconds: float = 6.0
    page_mse: bool = False       # the page plays clips through MediaSource on one <video>
    root: str = "/tmp/worlds"

    @property
    def max_blocks(self):
        return int(-(-self.max_seconds * self.out_fps // self.frames_per_block))


def from_env(env):
    return Config(max_seconds=float(env.get("WORLD_MAX_SECONDS", Config.max_seconds)),
                  ahead=int(env.get("WORLD_AHEAD", Config.ahead)),
                  idle_seconds=float(env.get("WORLD_IDLE_SECONDS", Config.idle_seconds)),
                  session_seconds=float(env.get("WORLD_SESSION_SECONDS", Config.session_seconds)),
                  clip_fps=float(env.get("WORLD_CLIP_FPS", Config.clip_fps)),
                  page_mse=env.get("WORLD_PAGE_MSE", "0") == "1")


@dataclass
class Segment:
    index: int
    start: float
    end: float
    path: str


@dataclass
class World:
    id: str
    owner: str
    mode: str
    dir: Path
    state: str = "preparing"     # preparing -> starting -> running -> ending -> ended
    global_prompt: str = ""
    first_frame: bytes = b""
    seed: int = 0
    steering: Steering = field(default_factory=Steering)
    submitted: int = 0           # blocks sent to the engine
    decoded: int = 0             # blocks whose frames came back
    frames: int = 0
    segments: List[Segment] = field(default_factory=list)
    fetched: int = 0
    held: float = 0.0            # clips the page held ahead of its playhead at its last call
    held_at: float = 0.0
    marks: list = field(default_factory=list)   # (block, when) of each prompt, until its block's clip is made
    flush_sent: bool = False
    video: Optional[str] = None
    last_seen: float = 0.0
    started_at: float = 0.0
    begun_at: float = 0.0
    ended_at: float = 0.0
    error: Optional[str] = None


class Hub:
    def __init__(self, cfg, clock=time.monotonic):
        self.cfg = cfg
        self.clock = clock
        self.cond = threading.Condition()
        self.worlds = {}
        self.active = None
        self.ready = False
        self.fps = cfg.fps
        self.lag_seconds = cfg.lag_seconds
        self._decode_at = None

    # ---- HTTP side ----

    def reserve(self, owner, mode):
        """A new world, holding the GPUs while its first frame is made; Busy when another world holds them."""
        with self.cond:
            self._expire()
            if not self.ready or self.active is not None:
                raise Busy()
            wid = secrets.token_hex(8)
            d = Path(self.cfg.root) / wid
            d.mkdir(parents=True, exist_ok=True)
            now = self.clock()
            w = World(id=wid, owner=owner, mode=mode, dir=d, last_seen=now, started_at=now,
                      seed=secrets.randbelow(2**31))
            self.worlds[wid] = w
            self.active = w
            return w

    def drop(self, w, error="failed"):
        with self.cond:
            w.state, w.error, w.ended_at = "ended", error, self.clock()
            if self.active is w:
                self.active = None
            self.cond.notify_all()

    def begin(self, w, global_prompt, first_frame_png):
        with self.cond:
            if w.state != "preparing":
                raise NotFound()
            w.global_prompt, w.first_frame, w.state = global_prompt, first_frame_png, "starting"
            w.last_seen = w.begun_at = self.clock()
            self.cond.notify_all()

    def get(self, owner, wid):
        with self.cond:
            w = self.worlds.get(wid)
            if w is None or w.owner != owner:
                raise NotFound()
            w.last_seen = self.clock()
            return w

    def segment(self, owner, wid, prompts, held=None):
        """Applies prompts to the blocks not yet generated, then waits for a segment the page has not had; answers
        every such segment at once. held: the clips the page holds ahead of its playhead."""
        with self.cond:
            w = self.get(owner, wid)
            if held is not None:
                w.held, w.held_at = held, self.clock()
            at = w.submitted * self.cfg.frames_per_block / self.cfg.out_fps
            applied = []
            if w.state in ("starting", "running"):
                for p in prompts:
                    motion = (w.steering.hold(p["keys"]) if p["kind"] == "keys"
                              else w.steering.apply(p["kind"], p["text"]))
                    applied.append({"motion": motion, "at": at})
                if prompts:
                    w.marks.append((w.submitted, self.clock()))
            self.cond.notify_all()
            deadline = self.clock() + self.cfg.wait_seconds
            while w.fetched >= len(w.segments) and not self._drained(w) and w.error is None:
                left = deadline - self.clock()
                if left <= 0:
                    break
                self.cond.wait(min(left, 1.0))
            w.last_seen = self.clock()
            if w.error is not None:
                raise RuntimeError(w.error)
            ready = w.segments[w.fetched:]
            if ready:
                w.fetched = len(w.segments)
                self.cond.notify_all()
            clips = [{"clip": f"api/worlds/{w.id}/clips/{s.index}.mp4", "start": s.start, "end": s.end}
                     for s in ready]
            return {"world": w.id, "applied": applied, "clips": clips, "done": self._drained(w),
                    "fps": round(self.fps, 2)}

    def end(self, owner, wid):
        with self.cond:
            w = self.get(owner, wid)
            if w.state in ("starting", "running"):
                w.state = "ending"
                self.cond.notify_all()
            deadline = self.clock() + self.cfg.wait_seconds
            while w.state != "ended" and self.clock() < deadline:
                self.cond.wait(1.0)
            if w.state != "ended" or w.error:
                raise RuntimeError(w.error or "end timed out")
            return {"seconds": w.frames / self.cfg.out_fps, "video": f"api/worlds/{w.id}/video.mp4"}

    def file(self, owner, wid, name):
        w = self.get(owner, wid)
        if name == "video.mp4":
            if not w.video:
                raise NotFound()
            return w.video
        for s in w.segments:
            if name == f"{s.index}.mp4":
                return s.path
        raise NotFound()

    def busy(self):
        with self.cond:
            self._expire()
            return self.active is not None

    # ---- scheduler side ----

    def next_job(self, timeout=1.0):
        """("start", world, seed, prompt, png) | ("step", world, block, keys, local) | ("flush", world) | None."""
        with self.cond:
            self._expire()
            w = self.active
            job = self._job(w) if w else None
            if job is None:
                # What the page holds plays out with no call to say so: look again soon.
                self.cond.wait(min(timeout, 0.1))
                w = self.active
                job = self._job(w) if w else None
            return job

    def _job(self, w):
        if w.state == "starting":
            w.state = "running"
            return ("start", w.id, w.seed, w.global_prompt, w.first_frame)
        if w.state == "running" and w.submitted >= self.cfg.max_blocks:
            w.state = "ending"
        if w.state == "running":
            in_flight = w.submitted - w.decoded
            unfetched = len(w.segments) - w.fetched
            if in_flight + unfetched + self._held(w) < self.cfg.ahead:
                b = w.submitted
                w.submitted += 1
                return ("step", w.id, b, tuple(w.steering.keys), w.steering.local())
            return None
        if w.state == "ending" and not w.flush_sent:
            w.flush_sent = True
            return ("flush", w.id)
        return None

    def on_frames(self, wid, block, n, clip, video):
        """The decoder's result for a block (n frames, its clip), or block -1 for the final flush (and the video)."""
        with self.cond:
            w = self.worlds.get(wid)
            if w is None:
                return
            start = w.frames / self.cfg.out_fps
            now = self.clock()
            if block > 0 and self._decode_at is not None and n and 0 < now - self._decode_at < 10:
                self.fps = 0.8 * self.fps + 0.2 * n / (now - self._decode_at)
            self._decode_at = now if block >= 0 else None
            if block >= 0:
                w.decoded += 1
            w.frames += n
            if clip:
                if not w.segments:
                    log.info("first clip %.0fms after the world began", (now - w.begun_at) * 1000)
                w.segments.append(Segment(len(w.segments), start, w.frames / self.cfg.out_fps, clip))
            if block >= 0:
                for b, t in [m for m in w.marks if m[0] <= block]:
                    log.info("prompt reached block %d %.0fms after it came", block, (now - t) * 1000)
                w.marks = [m for m in w.marks if m[0] > block]
            if block < 0:
                w.video, w.state, w.ended_at = video, "ended", self.clock()
                if self.active is w:
                    self.active = None
            self.cond.notify_all()

    def fail(self, wid, error):
        with self.cond:
            w = self.worlds.get(wid)
            if w is not None:
                w.error, w.state, w.ended_at = error, "ended", self.clock()
                if self.active is w:
                    self.active = None
            self.cond.notify_all()

    def set_ready(self):
        with self.cond:
            self.ready = True
            self.cond.notify_all()

    # ---- both ----

    def _held(self, w):
        played = (self.clock() - w.held_at) * self.cfg.clip_fps / self.cfg.frames_per_block
        return max(0.0, w.held - played)

    def _drained(self, w):
        return w.state == "ended" and w.fetched >= len(w.segments)

    def _expire(self):
        now = self.clock()
        w = self.active
        if w is not None and w.state in ("starting", "running") and (
                now - w.last_seen > self.cfg.idle_seconds or now - w.started_at > self.cfg.session_seconds):
            w.state = "ending"
            self.cond.notify_all()
        for wid, x in list(self.worlds.items()):
            if x.state == "ended" and now - x.ended_at > self.cfg.keep_seconds:
                shutil.rmtree(x.dir, ignore_errors=True)
                del self.worlds[wid]


def clean_root(root):
    """Worlds of a previous process are gone with it."""
    shutil.rmtree(root, ignore_errors=True)
    os.makedirs(root, exist_ok=True)
