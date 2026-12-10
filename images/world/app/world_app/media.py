"""H.264 files for the page: a short clip per segment, played at the generation rate, and the whole world at 16 fps."""
from pathlib import Path

import imageio.v2 as imageio

# yuv420p and faststart: what every browser's <video> plays from a plain GET.
FFMPEG = ["-preset", "veryfast", "-crf", "23", "-movflags", "+faststart"]
# Clips are fragmented MP4, which MediaSource takes and a plain <video> plays; the page asks for avc1.640028.
CLIP_FFMPEG = ["-preset", "veryfast", "-crf", "23", "-profile:v", "high", "-level:v", "4.0",
               "-movflags", "+frag_keyframe+empty_moov+default_base_moof"]


class WorldMedia:
    def __init__(self, directory, out_fps, clip_fps):
        self.dir = Path(directory)
        self.out_fps, self.clip_fps = out_fps, clip_fps
        self.path = self.dir / "world.mp4"
        self.writer = None
        self.clips = 0

    def _open(self, path, fps, params=FFMPEG):
        return imageio.get_writer(str(path), fps=fps, codec="libx264", quality=None, pixelformat="yuv420p",
                                  macro_block_size=16, ffmpeg_params=params, ffmpeg_log_level="error")

    def clip(self, frames):
        path = self.dir / f"c{self.clips}.mp4"
        self.clips += 1
        with self._open(path, self.clip_fps, CLIP_FFMPEG) as w:
            for f in frames:
                w.append_data(f)
        return str(path)

    def append(self, frames):
        if not len(frames):
            return
        if self.writer is None:
            self.writer = self._open(self.path, self.out_fps)
        for f in frames:
            self.writer.append_data(f)

    def close(self):
        if self.writer is None:
            return None
        self.writer.close()
        self.writer = None
        return str(self.path)
