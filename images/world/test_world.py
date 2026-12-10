"""The app's CPU tests: python3 -I images/world/test_world.py (the server tests need fastapi, httpx and pillow)."""
import base64
import hashlib
import hmac
import io
import os
import re
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "app"))

from world_app import moderation, motion, sessions, signing  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def decoded(h, w, block, n):
    """What the decoder hands back for a block: n frames, their clip, and for the flush (-1) the world's video."""
    clip = video = None
    if n:
        k = len(list(w.dir.glob("c*.mp4")))
        p = w.dir / f"c{k}.mp4"
        p.write_bytes(b"clip%d" % k)
        clip = str(p)
    if block < 0:
        p = w.dir / "world.mp4"
        p.write_bytes(b"world")
        video = str(p)
    h.on_frames(w.id, block, n, clip, video)


def _media():
    """media.py imports imageio at the top; clip_params needs none of it."""
    if "imageio" not in sys.modules:
        try:
            import imageio.v2  # noqa: F401
        except ImportError:
            import types
            stub = types.ModuleType("imageio")
            stub.v2 = types.ModuleType("imageio.v2")
            sys.modules["imageio"], sys.modules["imageio.v2"] = stub, stub.v2
    from world_app import media
    return media


def hub(**kw):
    root = tempfile.mkdtemp()
    cfg = sessions.Config(root=root, wait_seconds=0.2, **kw)
    h = sessions.Hub(cfg, clock=Clock())
    h.set_ready()
    return h


def started(h, owner="u1"):
    w = h.reserve(owner, "t2w")
    h.begin(w, "a forest", b"png")
    job = h.next_job(0)
    assert job[0] == "start", job
    return w


class MotionTest(unittest.TestCase):
    def test_reads_keys(self):
        self.assertEqual(motion.read_motion("慢慢往前走，再向左转"), ("J", "W"))
        self.assertEqual(motion.read_motion("turn right and walk forward"), ("L", "W"))
        self.assertEqual(motion.read_motion("角色停下来，抬头看天"), ("stop",))
        self.assertEqual(motion.read_motion("后退几步"), ("S",))
        self.assertEqual(motion.read_motion("前方出现一头鹿"), ())

    def test_left_turn_is_not_a_left_step(self):
        self.assertEqual(motion.read_motion("向左转"), ("J",))

    def test_steering_holds_keys_and_lines(self):
        s = motion.Steering()
        self.assertEqual(s.keys, ("W",))
        self.assertEqual(s.apply("camera", "向右转"), ["右转"])
        self.assertEqual(s.keys, ("L",))
        self.assertEqual(s.local(), "")
        self.assertEqual(s.apply("object", "前方小路上走出一头鹿"), [])
        self.assertEqual(s.keys, ("L",))
        s.apply("style", "变成水彩画风格")
        self.assertEqual(s.local(), "前方小路上走出一头鹿; 变成水彩画风格")
        self.assertEqual(s.apply("action", "stop here"), ["stop"])
        self.assertEqual(s.keys, ())
        with self.assertRaises(ValueError):
            s.apply("weather", "rain")

    def test_keys_from_the_keypad(self):
        """The page sends the keys it holds: at most one to move and one to look, never a key and its opposite."""
        self.assertEqual(motion.read_keys(["W", "J"]), ("W", "J"))
        self.assertEqual(motion.read_keys(["I"]), ("I",))
        self.assertEqual(motion.read_keys([]), ())
        for bad in (["X"], ["w"], ["W", "S"], ["J", "L"], ["W", "J", "I"], ["W", "W"], "W", [1], None):
            with self.assertRaises(ValueError, msg=bad):
                motion.read_keys(bad)

    def test_steering_holds_the_pressed_keys(self):
        s = motion.Steering()
        s.apply("style", "变成水彩画风格")
        self.assertEqual(s.hold(("A", "L")), ["A", "L"])
        self.assertEqual(s.keys, ("A", "L"))
        self.assertEqual(s.hold(()), [])
        self.assertEqual(s.keys, ())
        self.assertEqual(s.local(), "变成水彩画风格")


class ModerationTest(unittest.TestCase):
    def test_check(self):
        self.assertIsNone(moderation.check("黎明时的苔藓森林小路"))
        self.assertEqual(moderation.check("一个裸体的人"), "blocked")
        self.assertEqual(moderation.check("A NSFW scene"), "blocked")
        self.assertIsNone(moderation.check("Essex countryside"))
        self.assertEqual(moderation.check("x" * 301), "too_long")


class SigningTest(unittest.TestCase):
    KEY = "ab" * 32

    def headers(self, method, path, ts, rid="r1", user="u1", key=None):
        text = f"{method}\n{path}\n{ts}\n{rid}\n{user}"
        sig = hmac.new(bytes.fromhex(key or self.KEY), text.encode(), hashlib.sha256).hexdigest()
        return {"x-cf-timestamp": str(ts), "x-cf-request-id": rid, "x-cf-app-user": user, "x-cf-signature": sig}

    def test_good_bad_stale_replay(self):
        v = signing.Verifier(self.KEY, now=lambda: 5000)
        self.assertEqual(v.check("POST", "/api/worlds", self.headers("POST", "/api/worlds", 5000)), "u1")
        self.assertIsNone(v.check("POST", "/api/worlds", self.headers("POST", "/api/worlds", 5000)))  # replay
        self.assertIsNone(v.check("GET", "/api/worlds", self.headers("POST", "/api/worlds", 5000, rid="r2")))
        self.assertIsNone(v.check("POST", "/x", self.headers("POST", "/x", 4900, rid="r3")))
        self.assertIsNone(v.check("POST", "/x", self.headers("POST", "/x", 5000, rid="r4", key="cd" * 32)))
        self.assertIsNone(v.check("POST", "/x", {}))

    def test_without_key(self):
        self.assertEqual(signing.Verifier("").check("GET", "/", {}), "local")


class HubTest(unittest.TestCase):
    def test_one_world_at_a_time(self):
        h = hub()
        w = started(h)
        with self.assertRaises(sessions.Busy):
            h.reserve("u2", "t2w")
        with self.assertRaises(sessions.NotFound):
            h.get("u2", w.id)

    def test_not_ready_is_busy(self):
        h = sessions.Hub(sessions.Config(root=tempfile.mkdtemp()))
        with self.assertRaises(sessions.Busy):
            h.reserve("u1", "t2w")

    def test_pacing_and_segments(self):
        h = hub(ahead=2)
        w = started(h)
        j0, j1 = h.next_job(0), h.next_job(0)
        self.assertEqual(j0[:3], ("step", w.id, 0))
        self.assertEqual(j0[3], ("W",))
        self.assertEqual(j1[2], 1)
        self.assertIsNone(h.next_job(0))                  # two in flight: wait
        decoded(h, w, 0, 12)
        self.assertIsNone(h.next_job(0))                  # one in flight, one unfetched
        out = h.segment("u1", w.id, [{"kind": "camera", "text": "向左转"}])
        self.assertEqual(out["clips"], [{"clip": f"api/worlds/{w.id}/clips/0.mp4", "start": 0.0, "end": 0.75}])
        self.assertEqual(out["applied"], [{"motion": ["左转"], "at": 1.5}])
        j2 = h.next_job(0)
        self.assertEqual((j2[2], j2[3]), (2, ("J",)))
        self.assertEqual(h.file("u1", w.id, "0.mp4"), str(w.dir / "c0.mp4"))
        with self.assertRaises(sessions.NotFound):
            h.file("u1", w.id, "video.mp4")

    def test_keys_steer_from_the_next_block(self):
        h = hub(ahead=2)
        w = started(h)
        h.next_job(0), h.next_job(0)
        decoded(h, w, 0, 12)
        out = h.segment("u1", w.id, [{"kind": "keys", "keys": ("W", "J")}])
        self.assertEqual(out["applied"], [{"motion": ["W", "J"], "at": 1.5}])
        self.assertEqual(h.next_job(0)[2:4], (2, ("W", "J")))
        self.assertEqual(w.steering.local(), "")

    def test_empty_decode_makes_no_segment(self):
        h = hub()
        w = started(h)
        h.next_job(0)
        decoded(h, w, 0, 0)
        self.assertEqual(w.segments, [])
        self.assertEqual(w.decoded, 1)

    def test_end_flushes_and_frees(self):
        h = hub()
        w = started(h)
        h.next_job(0)
        decoded(h, w, 0, 12)
        result = {}
        t = threading.Thread(target=lambda: result.update(h.end("u1", w.id)))
        h.cfg.wait_seconds = 5
        t.start()
        for _ in range(50):
            if w.state == "ending":
                break
            time.sleep(0.01)
        self.assertEqual(h.next_job(0), ("flush", w.id))
        decoded(h, w, -1, 5)
        t.join(2)
        self.assertEqual(result, {"seconds": 17 / 16, "video": f"api/worlds/{w.id}/video.mp4"})
        self.assertFalse(h.busy())
        self.assertEqual(h.file("u1", w.id, "video.mp4"), str(w.dir / "world.mp4"))
        out = h.segment("u1", w.id, [{"kind": "object", "text": "too late"}])
        self.assertEqual([c["clip"] for c in out["clips"]], [f"api/worlds/{w.id}/clips/{i}.mp4" for i in (0, 1)])
        self.assertEqual((out["done"], out["applied"]), (True, []))

    def test_max_blocks_end_by_themselves(self):
        h = hub(max_seconds=1.5, ahead=8)
        w = started(h)
        self.assertEqual(h.cfg.max_blocks, 2)
        self.assertEqual([h.next_job(0)[0] for _ in range(3)], ["step", "step", "flush"])

    def test_idle_world_ends_and_old_ones_go(self):
        h = hub(idle_seconds=90, keep_seconds=100)
        w = started(h)
        h.clock.t += 91
        self.assertEqual(h.next_job(0), ("flush", w.id))
        decoded(h, w, -1, 0)
        self.assertFalse(h.busy())
        h.clock.t += 101
        h.busy()
        self.assertNotIn(w.id, h.worlds)
        self.assertFalse(w.dir.exists())

    def test_world_ends_at_session_seconds_paused_or_not(self):
        """One world at a time: a page that keeps pausing under the idle timeout still lets go after a minute."""
        h = hub(session_seconds=60, idle_seconds=90, ahead=1)
        w = started(h)
        h.next_job(0)
        decoded(h, w, 0, 12)
        h.clock.t += 59
        self.assertIsNone(h.next_job(0))
        self.assertEqual(w.state, "running")
        h.clock.t += 2
        self.assertEqual(h.next_job(0), ("flush", w.id))
        decoded(h, w, -1, 5)
        self.assertFalse(h.busy())
        out = h.segment("u1", w.id, [])
        self.assertEqual(([c["clip"] for c in out["clips"]], out["done"]),
                         ([f"api/worlds/{w.id}/clips/{i}.mp4" for i in (0, 1)], True))
        self.assertEqual(h.end("u1", w.id)["video"], f"api/worlds/{w.id}/video.mp4")

    def test_session_and_idle_seconds_from_env(self):
        cfg = sessions.from_env({})
        self.assertEqual((cfg.session_seconds, cfg.idle_seconds), (60.0, 90.0))
        cfg = sessions.from_env({"WORLD_SESSION_SECONDS": "45", "WORLD_IDLE_SECONDS": "30"})
        self.assertEqual((cfg.session_seconds, cfg.idle_seconds), (45.0, 30.0))

    def test_fifteen_seconds_are_twenty_blocks(self):
        self.assertEqual(sessions.from_env({"WORLD_MAX_SECONDS": "15"}).max_blocks, 20)

    def test_segments_answer_every_ready_clip_and_wait_for_one(self):
        """Clips ready while the page's last call crossed the link come back in one answer, not one call each."""
        h = hub(ahead=3)
        w = started(h)
        for b in range(3):
            h.next_job(0)
        decoded(h, w, 0, 12)
        decoded(h, w, 1, 12)
        out = h.segment("u1", w.id, [])
        self.assertEqual(out["clips"], [{"clip": f"api/worlds/{w.id}/clips/0.mp4", "start": 0.0, "end": 0.75},
                                        {"clip": f"api/worlds/{w.id}/clips/1.mp4", "start": 0.75, "end": 1.5}])
        self.assertEqual(w.fetched, 2)
        result = {}
        t = threading.Thread(target=lambda: result.update(h.segment("u1", w.id, [])))
        t.start()                                         # nothing ready: held until a clip is
        time.sleep(0.05)
        self.assertEqual(result, {})
        decoded(h, w, 2, 12)
        t.join(2)
        self.assertEqual([c["clip"] for c in result["clips"]], [f"api/worlds/{w.id}/clips/2.mp4"])

    def test_drop_frees(self):
        h = hub()
        w = h.reserve("u1", "t2w")
        h.drop(w)
        self.assertFalse(h.busy())

    def test_three_segments_ahead_unless_world_ahead_says_otherwise(self):
        self.assertEqual(sessions.from_env({}).ahead, 3)
        cfg = sessions.from_env({"WORLD_AHEAD": "5", "WORLD_MAX_SECONDS": "30"})
        self.assertEqual((cfg.ahead, cfg.max_seconds), (5, 30.0))
        h = hub(ahead=sessions.from_env({}).ahead)
        started(h)
        self.assertEqual([(h.next_job(0) or ("wait",))[0] for _ in range(4)], ["step", "step", "step", "wait"])

    def test_what_the_page_holds_counts_against_ahead_and_plays_out(self):
        """The page reports the clips it holds ahead of its playhead; they count like unfetched ones and play out at
        WORLD_CLIP_FPS, so generation stays a fixed number of clips ahead of the picture, not of the last call."""
        self.assertEqual(sessions.from_env({"WORLD_CLIP_FPS": "9"}).clip_fps, 9.0)
        h = hub(ahead=2, clip_fps=9)
        h.cfg.wait_seconds = 0
        w = started(h)
        h.segment("u1", w.id, [], held=1.5)
        self.assertEqual(h.next_job(0)[:3], ("step", w.id, 0))   # 0 + 1.5 < 2
        self.assertIsNone(h.next_job(0))                          # 1 + 1.5
        h.clock.t += 12 / 9                                        # one clip played out: 1 + 0.5
        self.assertEqual(h.next_job(0)[2], 1)
        h.segment("u1", w.id, [], held=0)
        self.assertIsNone(h.next_job(0))                          # two in flight

    def test_prompt_and_first_clip_times_are_logged(self):
        h = hub(ahead=2)
        h.cfg.wait_seconds = 0
        w = started(h)
        h.next_job(0), h.next_job(0)
        h.clock.t += 1.5
        with self.assertLogs("world", "INFO") as logs:
            decoded(h, w, 0, 12)
        self.assertIn("first clip 1500ms after the world began", "\n".join(logs.output))
        out = h.segment("u1", w.id, [{"kind": "camera", "text": "向左转"}])
        self.assertEqual(out["applied"][0]["at"], 1.5)                # block 2: blocks 0 and 1 were already sent
        h.clock.t += 0.5
        decoded(h, w, 1, 12)
        self.assertEqual(h.next_job(0)[2], 2)
        h.clock.t += 1.25
        with self.assertLogs("world", "INFO") as logs:
            decoded(h, w, 2, 12)
        self.assertIn("prompt reached block 2 1750ms after it came", "\n".join(logs.output))
        self.assertEqual(w.marks, [])

    def test_page_mse_only_when_world_page_mse_says_so(self):
        self.assertFalse(sessions.from_env({}).page_mse)
        self.assertFalse(sessions.from_env({"WORLD_PAGE_MSE": "0"}).page_mse)
        self.assertTrue(sessions.from_env({"WORLD_PAGE_MSE": "1"}).page_mse)


class MediaTest(unittest.TestCase):
    def test_clips_are_fragmented_for_media_source_and_the_world_is_not(self):
        """MediaSource takes fragmented MP4 only; a plain <video> plays it too. The saved world.mp4 stays faststart."""
        src = (Path(__file__).resolve().parent / "app" / "world_app" / "media.py").read_text()
        frag = ["-movflags", "+frag_keyframe+empty_moov+default_base_moof"]
        p = _media().clip_params({})
        self.assertEqual(p[-2:], frag)
        self.assertEqual(p[p.index("-crf") + 1], "23")
        # the page asks MediaSource for avc1.640028: High profile, level 4.0
        i = p.index("-profile:v")
        self.assertEqual(p[i:i + 4], ["-profile:v", "high", "-level:v", "4.0"])
        self.assertTrue("-vf" not in p and "-maxrate" not in p)
        q = _media().clip_params({"WORLD_CLIP_WIDTH": "832", "WORLD_CLIP_CRF": "28", "WORLD_CLIP_MAXRATE": "350"})
        self.assertEqual(q[q.index("-crf") + 1], "28")
        i = q.index("-maxrate")
        self.assertEqual(q[i:i + 4], ["-maxrate", "350k", "-bufsize", "700k"])
        self.assertEqual(q[q.index("-vf") + 1], "scale=832:-16")
        self.assertEqual(q[-2:], frag)
        self.assertIn('"+faststart"', re.search(r"^FFMPEG = (\[.*?\])", src, re.S | re.M).group(1))
        self.assertRegex(_fn_py(src, "clip"), r"self\._open\(path, self\.clip_fps, CLIP_FFMPEG\)")
        self.assertNotIn("CLIP_FFMPEG", _fn_py(src, "append"))


def _fn_py(src, name):
    return re.search(r"    def %s\(.*?(?=\n    def |\Z)" % name, src, re.S).group(0)


def _js():
    return (Path(__file__).resolve().parent / "app" / "static" / "app.js").read_text()


def _fn(js, name):
    return re.search(r"function %s\((.*?)\n  \}" % name, js, re.S).group(1)


class PageTest(unittest.TestCase):
    def test_clips_download_as_soon_as_they_are_known(self):
        """A clip fetched into a blob when its segment answers, not when the clip before it starts playing: the
        link's round trip is off the playback path (12-10, creative: a 0.75 s clip every 1.4 s)."""
        js = _js()
        self.assertIn("pump()", _fn(js, "enqueue"))
        pump = _fn(js, "pump")
        self.assertIn("fetch(c.url)", pump)
        self.assertIn("URL.createObjectURL", pump)
        self.assertIn("arrayBuffer()", pump)   # MediaSource appends the bytes

    def test_at_most_three_clips_download_at_once(self):
        pump = _fn(_js(), "pump")
        self.assertIn("if (player.fetching >= 3) return;", pump)
        self.assertIn("player.fetching--", pump)

    def test_playback_rate_follows_the_buffer(self):
        """Under one clip waiting the page slows to 0.9, over three it speeds up to 1.05, over four to 1.15, else it
        plays at 1."""
        js = _js()
        pace = _fn(js, "pace")
        self.assertRegex(pace, r"n < 1 \? 0\.9 : n > 4 \? 1\.15 : n > 3 \? 1\.05 : 1")
        self.assertIn("v.defaultPlaybackRate = v.playbackRate", pace)
        self.assertIn("pace(", _fn(js, "playNext"))
        self.assertIn("pace(", _fn(js, "mseKick"))

    def test_mse_plays_every_clip_on_one_video(self):
        """With world's WORLD_PAGE_MSE and a MediaSource for H.264, clips go into one SourceBuffer in sequence mode:
        no switch between two videos. Without either, the two videos play as before."""
        js = _js()
        self.assertIn("const CODEC = 'video/mp4; codecs=\"avc1.640028\"';", js)
        self.assertRegex(js, r"r\.mse && window\.MediaSource && MediaSource\.isTypeSupported\(CODEC\)")
        opened = _fn(js, "openMse")
        self.assertIn('sb.mode = "sequence"', opened)
        self.assertIn("if (player.mse) return mseKick();", _fn(js, "kick"))
        feed = _fn(js, "mseFeed")
        self.assertIn("appendBuffer(c.data)", feed)
        self.assertIn("sb.remove(0, v.currentTime - 30)", feed)   # what played 30 s ago leaves the buffer
        self.assertIn("m.appending || m.removing", feed)         # updating clears before updateend runs
        self.assertIn("endOfStream()", feed)

    def test_mse_counts_stalls_and_refills_before_playing_again(self):
        js = _js()
        opened = _fn(js, "openMse")
        self.assertIn("v.onwaiting", opened)
        self.assertIn("BUFFER", _fn(js, "mseKick"))
        self.assertIn("stall(", opened)
        self.assertIn("stall(", _fn(js, "playNext"))
        self.assertIn("player.stats.stalls++", _fn(js, "stall"))

    def test_mse_always_lets_the_world_finish(self):
        """drained() must resolve: a dry stop on the last clip, a failed append and a lost clip all end the wait."""
        js = _js()
        kick = _fn(js, "mseKick")
        self.assertIn("if (!n && last) { m.shown = []; wake(); return; }", kick)
        feed = _fn(js, "mseFeed")
        self.assertIn("mseFailed(m)", feed)
        self.assertIn(".lost", feed)
        self.assertIn("player.mse !== m", _fn(js, "openMse"))

    def test_stop_releases_the_media_source(self):
        stop = _fn(_js(), "stopPlayer")
        self.assertIn("player.mse = null", stop)
        self.assertIn("v.onwaiting = v.ontimeupdate = null", stop)

    def test_playback_waits_for_a_buffer(self):
        """Playback starts, and restarts after running dry, only with BUFFER clips downloaded, or what is left at
        the end."""
        js = _js()
        self.assertRegex(js, r"const BUFFER = 2;")
        kick = _fn(js, "kick")
        self.assertIn("BUFFER", kick)
        self.assertIn("w.done", kick)
        self.assertIn("!c || !c.blob", _fn(js, "playNext"))

    def test_loop_takes_every_clip_and_never_sleeps(self):
        """The segments call is held by world until a clip is ready (sessions.Hub.segment): no sleep between."""
        loop = _fn(_js(), "loop")
        self.assertIn("for (const c of r.clips) enqueue(", loop)
        self.assertNotIn("sleep(", loop)
        self.assertIn("stats: takeStats()", loop)

    def test_played_blobs_are_released(self):
        js = _js()
        self.assertIn("URL.revokeObjectURL", _fn(js, "setSrc"))
        self.assertIn("setSrc(", _fn(js, "preload"))
        self.assertIn("setSrc(", _fn(js, "playNext"))

    def test_room_lets_four_clips_wait(self):
        """More clips may wait than playback needs to start (BUFFER): a page waiting for its buffer still asks for
        segments. With two (= BUFFER) a dry page stopped asking and world idled: 6 FPS on rc, 12-10."""
        js = _js()
        self.assertIn("waiting() < 4", _fn(js, "room"))
        self.assertIn("player.clips.length + ", _fn(js, "waiting"))

    def test_clips_that_come_with_their_bytes_skip_the_download(self):
        js = _js()
        self.assertIn("data: c.data", _fn(js, "loop"))
        enqueue = _fn(js, "enqueue")
        self.assertIn("unpack(clip)", enqueue)
        unpack = _fn(js, "unpack")
        self.assertIn("atob(", unpack)
        self.assertIn("c.fetching = c.ready = true", unpack)

    def test_prompts_do_not_wait_for_room(self):
        """A prompt goes out with the next segments call even while four clips wait: otherwise it waits for one of
        them to play first."""
        js = _js()
        self.assertIn("w.queue.length", _fn(js, "room"))
        press = _fn(js, "press")
        self.assertIn("wake()", press)
        self.assertIn("t0: performance.now()", press)

    def test_keypad_replaces_the_prompt_box(self):
        """Iris only takes WASD and the view keys (Feng 12-10): the composer holds a keypad, the layout stays."""
        html = (Path(__file__).resolve().parent / "app" / "static" / "index.html").read_text()
        self.assertEqual(sorted(re.findall(r'data-key="(\w+)"', html)), sorted("WASDIKJL") + ["stop"])
        self.assertNotIn("data-kind", html)
        self.assertNotIn('id="prompt"', html)
        self.assertIn('class="composer keypad"', html)
        self.assertEqual(html.count('class="kind key'), 9)

    def test_keyboard_drives_the_keypad(self):
        js = _js()
        keymap = re.search(r"const KEYMAP = \{(.*?)\};", js, re.S).group(1)
        for key, to in (("w", "W"), ("a", "A"), ("s", "S"), ("d", "D"), ("ArrowUp", "I"), ("ArrowDown", "K"),
                        ("ArrowLeft", "J"), ("ArrowRight", "L"), ('" "', "stop")):
            self.assertRegex(keymap, r'(^|[ ,])%s: "%s"' % (re.escape(key), to))
        down = re.search(r'document\.addEventListener\("keydown", \(e\) => \{(.*?)\n  \}\);', js, re.S).group(1)
        self.assertIn('$("world").hidden', down)   # the opening's prompt box keeps its keys
        self.assertIn("TEXTAREA", down)
        self.assertIn("press(", down)

    def test_a_press_holds_one_key_per_group_until_pressed_again(self):
        """motion.Steering holds keys until the next ones: the page sends what it holds, one move and one look."""
        js = _js()
        press = _fn(js, "press")
        self.assertIn('if (k === "stop") keys.move = keys.look = null;', press)
        self.assertIn("else if (MOVE.includes(k)) keys.move = keys.move === k ? null : k;", press)
        self.assertIn("else keys.look = keys.look === k ? null : k;", press)
        self.assertIn("w.queue.splice(0).forEach(reject)", press)   # only the latest keys go out
        self.assertIn('kind: "keys", keys: q.keys', _fn(js, "loop"))
        self.assertIn('b.dataset.key === keys.move || b.dataset.key === keys.look', _fn(js, "showKeys"))
        self.assertNotIn("Camera, read from the prompt", js)

    def test_first_frame_uploads_small(self):
        """The link to world carries about 150 KB/s: the first frame goes up at about 100 KB (reports/cr32/upload/sizes.md)."""
        js = _js()
        m = re.search(r"const UPLOAD_WIDTH = (\d+), UPLOAD_WEBP = ([\d.]+), UPLOAD_JPEG = ([\d.]+);", js)
        self.assertEqual(m.groups(), ("1280", "0.55", "0.45"))
        upload = re.search(r'\$\("file"\)\.addEventListener\("change", \(\) => \{(.*?)\n  \}\);', js, re.S).group(1)
        self.assertIn("UPLOAD_WIDTH / img.width", upload)
        self.assertIn('toDataURL("image/webp", UPLOAD_WEBP)', upload)
        self.assertIn('toDataURL("image/jpeg", UPLOAD_JPEG)', upload)
        self.assertNotIn("1280 / img.width", upload)

    def test_playback_starts_with_buffer_clips_every_time(self):
        """Playback starts, and restarts after running dry, with BUFFER clips in hand (12-10: the first clip alone ran
        dry before the second came over the link)."""
        js = _js()
        kick, mse_kick = _fn(js, "kick"), _fn(js, "mseKick")
        self.assertNotIn("player.started ? BUFFER : 1", kick)
        self.assertNotIn("player.started ? BUFFER : 1", mse_kick)
        self.assertIn("n >= BUFFER", kick)
        self.assertIn("n < BUFFER && !last", mse_kick)
        self.assertIn("player.started = false", _fn(js, "stopPlayer"))

    def test_page_reports_what_it_holds_and_its_latencies(self):
        """world paces generation by held (sessions.Hub); open, first and prompt split the page's latency."""
        js = _js()
        self.assertIn("held: held()", _fn(js, "loop"))
        stats = _fn(js, "newStats")
        for k in ("open_ms", "first_ms", "prompt_ms"):
            self.assertIn(f"{k}: 0", stats)
        shown = _fn(js, "shown")
        self.assertIn("player.stats.clips++", shown)
        self.assertIn("first_ms", shown)
        self.assertIn("prompt_ms", shown)
        self.assertIn("shown(c)", _fn(js, "playNext"))
        self.assertIn("shown(s[0].c)", _fn(js, "openMse"))
        self.assertIn("w.marks.push", _fn(js, "settle"))

    def test_videos_without_a_src_yet(self):
        """dataset.src is undefined until a video gets its first clip: reading it as a string threw on Enter."""
        self.assertNotRegex(_js(), r"dataset\.src\.startsWith")

    def test_preload_leaves_the_showing_video_alone(self):
        """Loading the next clip into the video still on screen blanks it to the black stage until the new one plays."""
        js = (Path(__file__).resolve().parent / "app" / "static" / "app.js").read_text()
        preload = re.search(r"function preload\(\) \{(.*?)\n  \}", js, re.S).group(1)
        self.assertIn("if (!next.hidden) return;", preload)
        onplaying = re.search(r"v\.onplaying = \(\) => \{(.*?)\};", js, re.S).group(1)
        self.assertLess(onplaying.index("old.hidden = true"), onplaying.index("preload()"))

    def test_closing_the_page_ends_the_world(self):
        """There is one world at a time: left to the 90 s idle timeout, a closed tab keeps everyone else out."""
        js = (Path(__file__).resolve().parent / "app" / "static" / "app.js").read_text()
        m = re.search(r'addEventListener\("pagehide", \(\) => \{(.*?)\n  \}\);', js, re.S)
        self.assertIsNotNone(m, "no pagehide listener")
        body = m.group(1)
        self.assertIn('w.state !== "ended"', body)
        self.assertIn('fetch(`api/worlds/${w.id}/end`, { method: "POST", keepalive: true })', body)
        self.assertNotIn("call(", body)
        self.assertNotIn("headers", body)


B124 = {"WORLD_DENOISING_STEPS": "1000,667,333", "WORLD_VAE_TYPE": "taew2_2", "WM7_SKIP_CTX": "1",
        "WM7_NOSYNC": "1", "WM7_A2A_OVERLAP": "1", "WM7_QKV": "1", "WM7_ADAPTER_CACHE": "1"}


class TuningTest(unittest.TestCase):
    """wm7's B124 settings: each one off unless its environment variable is set, so a rollback is an env change."""

    def test_everything_off_by_default(self):
        from world_app import tuning
        self.assertEqual(tuning.overrides({}), {})
        self.assertEqual(tuning.config({}), tuning.CONFIG)
        self.assertEqual(tuning.hooks({}, 4), [])
        env = {"RANK": "0", "WORLD_SIZE": "4", "HK_CACHE_DIR": "/cache/hk/rank0"}
        tuning.decode_env(env)
        self.assertEqual(env, {"RANK": "0", "WORLD_SIZE": "4", "HK_CACHE_DIR": "/cache/hk/rank0"})

    def test_b124_iris_config(self):
        from world_app import tuning
        self.assertEqual(tuning.overrides(B124), {"denoising_step_list": [1000, 667, 333], "vae_type": "taew2_2"})

    def test_overlay_keeps_the_stock_config(self):
        try:
            from omegaconf import OmegaConf
        except ImportError as e:
            raise unittest.SkipTest(f"needs omegaconf: {e}")
        from world_app import tuning
        d = Path(tempfile.mkdtemp())
        (d / "base.yaml").write_text("vae_type: fantasydecoder\nseed: 42\ndenoising_step_list: [1000, 750, 500, 250]\n")
        cfg = OmegaConf.load(tuning.config(B124, base=str(d / "base.yaml"), out_dir=str(d)))
        self.assertEqual((cfg.vae_type, cfg.seed, list(cfg.denoising_step_list)), ("taew2_2", 42, [1000, 667, 333]))

    def test_rank_hooks(self):
        from world_app import tuning
        self.assertEqual(tuning.hooks(B124, 4), ["ulysses_x", "variants", "nosync", "adapter_cache"])
        self.assertEqual(tuning.hooks(B124, 1), ["variants", "nosync", "adapter_cache"])
        self.assertEqual(tuning.hooks({"WM7_A2A_OVERLAP": "1"}, 4), ["ulysses_x"])

    def test_decode_child_drops_the_rank_environment(self):
        """hk's linear takes WORLD_SIZE > 1 for pinned-only: the decoder's own GEMM shapes were never timed (wm7 A1)."""
        from world_app import tuning
        d = Path(tempfile.mkdtemp()) / "hk-dec"
        env = {"RANK": "0", "WORLD_SIZE": "4", "LOCAL_RANK": "0", "MASTER_PORT": "29511", "PATH": "/usr/bin",
               "HK_CACHE_DIR": "/cache/hk/rank0", "WM7_DECODE_SCRUB": "1", "WM7_DECODE_HKDIR": str(d)}
        tuning.decode_env(env)
        self.assertFalse({"RANK", "WORLD_SIZE", "LOCAL_RANK", "MASTER_PORT"} & set(env))
        self.assertEqual((env["HK_CACHE_DIR"], env["PATH"]), (str(d), "/usr/bin"))
        self.assertTrue(d.is_dir())

    def test_image_applies_nosync_patch_and_start_pins_the_fused_shape_only_when_asked(self):
        here = Path(__file__).resolve().parent
        df = (here / "Dockerfile").read_text()
        for line in ("-i /tmp/world/nosync.patch",
                     "/usr/bin/grep -q _WM7_NOSYNC /opt/abot-world/abot_world/iris/wan/modules/attention.py"):
            self.assertTrue(line in df, f"Dockerfile has no {line!r}")
        sh = (here / "app" / "start.sh").read_text()
        m = re.search(r'if \[\[ \$\{WM7_QKV:-0\} == 1 .*?\nfi\n', sh, re.S)
        self.assertIsNotNone(m, "start.sh doesn't gate the fused q/k/v pin on WM7_QKV")
        self.assertIn("-m wm7.pin", m.group(0))
        self.assertLess(sh.index("-m wm7.pin"), sh.index("for r in $(seq"))
        self.assertEqual(sh.count("-m wm7.pin"), 1)


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from fastapi.testclient import TestClient  # noqa: F401
            from PIL import Image  # noqa: F401
        except ImportError as e:
            raise unittest.SkipTest(f"needs fastapi/httpx/pillow: {e}")

    def client(self, key=""):
        from fastapi.testclient import TestClient
        from world_app import server

        h = hub()
        h.cfg.wait_seconds = 0.2
        return h, TestClient(server.build(h, signing.Verifier(key)))

    @staticmethod
    def picture():
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (800, 600), (200, 30, 30)).save(buf, "JPEG")
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()

    def test_page_and_health(self):
        h, c = self.client()
        r = c.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn('src="app.js"', r.text)
        self.assertNotIn('"/', r.text.replace('"/apps', ""))  # relative paths only
        self.assertEqual(c.get("/health").status_code, 200)
        self.assertEqual(c.get("/nope.txt").status_code, 404)

    def test_world_flow(self):
        h, c = self.client()
        url = self.picture()
        r = c.post("/api/worlds", json={"mode": "i2w", "image": url, "prompt": "黎明时的苔藓森林小路"})
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertTrue(body["first_frame"].startswith("data:image/jpeg;base64,"))
        self.assertEqual(body["enhanced"]["environment"], "黎明时的苔藓森林小路")
        self.assertEqual(body["max_seconds"], 60.0)
        w = h.worlds[body["id"]]
        self.assertEqual(w.global_prompt, "黎明时的苔藓森林小路。第一人称视角，镜头平稳地在场景中移动，画面连续自然。")
        self.assertEqual(c.post("/api/worlds", json={"mode": "i2w", "image": url}).status_code, 503)
        h.next_job(0), h.next_job(0)
        decoded(h, w, 0, 12)
        r = c.post(f"/api/worlds/{w.id}/segments", json={"prompts": [{"kind": "object", "text": "一头鹿"}]})
        self.assertEqual([x["clip"] for x in r.json()["clips"]], [f"api/worlds/{w.id}/clips/0.mp4"])
        # The clip's bytes ride in the answer: no GET, so no second trip over the link, before it can play.
        self.assertEqual(base64.b64decode(r.json()["clips"][0]["data"]), b"clip0")
        self.assertEqual(c.get(f"/api/worlds/{w.id}/clips/0.mp4").content, b"clip0")
        r = c.post(f"/api/worlds/{w.id}/segments", json={"prompts": [{"kind": "object", "text": "porn"}]})
        self.assertEqual((r.status_code, r.json()), (400, {"error": "blocked"}))
        r = c.post(f"/api/worlds/{w.id}/segments", json={"prompts": [{"kind": "weather", "text": "rain"}]})
        self.assertEqual(r.status_code, 400)

    def test_keys_are_checked(self):
        h, c = self.client()
        w = h.worlds[c.post("/api/worlds", json={"mode": "i2w", "image": self.picture()}).json()["id"]]
        h.cfg.wait_seconds = 0
        r = c.post(f"/api/worlds/{w.id}/segments", json={"prompts": [{"kind": "keys", "keys": ["S", "L"]}]})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["applied"][0]["motion"], ["S", "L"])
        self.assertEqual(w.steering.keys, ("S", "L"))
        for bad in (["X"], ["W", "S"], ["W", "J", "I"], "W", None):
            r = c.post(f"/api/worlds/{w.id}/segments", json={"prompts": [{"kind": "keys", "keys": bad}]})
            self.assertEqual(r.status_code, 400, bad)
        self.assertEqual(w.steering.keys, ("S", "L"))

    def test_page_reports_its_playback(self):
        """The page's own stalls reach world's log: the only way to see a real browser's playback over the link."""
        h, c = self.client()
        with self.assertLogs("world", "INFO") as logs:
            r = c.post("/api/worlds", json={"mode": "i2w", "image": self.picture()})
        self.assertRegex("\n".join(logs.output), r"first frame \d+ms")
        w = h.worlds[r.json()["id"]]
        h.next_job(0), h.next_job(0)
        decoded(h, w, 0, 12)
        self.assertFalse(r.json()["mse"])
        h.cfg.wait_seconds = 0                         # the calls below find no new clip: answer at once
        stats = {"clips": 3, "stalls": 1, "stall_ms": 420.7, "max_stall_ms": 300, "fetch_ms": 650, "post_ms": 700,
                 "x": "no"}
        with self.assertLogs("world", "INFO") as logs:
            r = c.post(f"/api/worlds/{w.id}/segments", json={"prompts": [], "stats": stats})
        self.assertEqual(r.status_code, 200)
        self.assertIn("page clips 3 stalls 1 stall 421ms max 300ms fetch 650ms post 700ms open 0ms first 0ms "
                      "prompt 0ms held 0.00", "\n".join(logs.output))
        self.assertNotIn(w.id, "\n".join(logs.output))
        stats.update(open_ms=1800.2, first_ms=2400, prompt_ms=3900)
        with self.assertLogs("world", "INFO") as logs:
            c.post(f"/api/worlds/{w.id}/segments", json={"prompts": [], "stats": stats, "held": 1.25})
        self.assertIn("open 1800ms first 2400ms prompt 3900ms held 1.25", "\n".join(logs.output))
        self.assertEqual(w.held, 1.25)
        for bad in (-1, 101, "2", True):
            c.post(f"/api/worlds/{w.id}/segments", json={"prompts": [], "held": bad})
            self.assertEqual(w.held, 1.25, bad)
        for bad in ("lots", {"clips": "3"}, {"clips": -1}, {"stall_ms": 1e12}):
            with self.assertLogs("world", "INFO") as logs:
                r = c.post(f"/api/worlds/{w.id}/segments", json={"prompts": [], "stats": bad})
            self.assertEqual(r.status_code, 200)
            self.assertFalse(any(" page clips" in x for x in logs.output), bad)

    def test_bad_inputs(self):
        h, c = self.client()
        url = self.picture()
        self.assertEqual(c.post("/api/worlds", json={"mode": "i2w", "image": "data:image/gif;base64,AAAA"}).status_code, 400)
        self.assertFalse(h.busy())
        self.assertEqual(c.post("/api/worlds", json={"mode": "i2w", "image": url, "prompt": "一个裸体的人"}).json(),
                         {"error": "blocked"})
        self.assertEqual(c.post("/api/worlds", json={"mode": "t2w", "prompt": "森林"}).status_code, 400)
        self.assertEqual(c.post("/api/worlds", json={"mode": "i2w"}).status_code, 400)
        r = c.post("/api/worlds", json={"mode": "i2w", "image": url, "prompt": ""})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["enhanced"]["environment"], "图片里的这个地方")

    def test_signature_required_with_key(self):
        key = "ab" * 32
        h, c = self.client(key)
        self.assertEqual(c.get("/").status_code, 401)
        self.assertEqual(c.get("/health").status_code, 200)
        ts, rid, user = int(time.time()), "rid-1", "user-a"
        text = f"GET\n/app.js\n{ts}\n{rid}\n{user}"
        sig = hmac.new(bytes.fromhex(key), text.encode(), hashlib.sha256).hexdigest()
        r = c.get("/app.js", headers={"x-cf-timestamp": str(ts), "x-cf-request-id": rid, "x-cf-app-user": user,
                                      "x-cf-signature": sig})
        self.assertEqual(r.status_code, 200)


if __name__ == "__main__":
    unittest.main()
