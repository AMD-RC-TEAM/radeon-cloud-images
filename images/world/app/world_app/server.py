"""HTTP for the page, behind vf-apps-proxy: the page itself, worlds, segments, clips and the saved video.

Every call but /health must carry the proxy's signature. The log line per call has the route's template, never
the path: the page's address holds the user's ticket, and ids are the user's.
"""
import logging
import time
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse

from world_app import firstframe, moderation
from world_app.motion import KINDS
from world_app.sessions import Busy, NotFound

log = logging.getLogger("world")
STATIC = Path(__file__).resolve().parent.parent / "static"
PAGES = {"": ("index.html", "text/html; charset=utf-8"), "index.html": ("index.html", "text/html; charset=utf-8"),
         "app.css": ("app.css", "text/css; charset=utf-8"), "app.js": ("app.js", "text/javascript; charset=utf-8")}
MAX_PROMPTS = 5
STATS = ("clips", "stalls", "stall_ms", "max_stall_ms", "fetch_ms", "post_ms")


def _page_stats(stats):
    """The page's playback since its last call, as whole numbers, or None for anything else."""
    if not isinstance(stats, dict):
        return None
    out = []
    for k in STATS:
        v = stats.get(k)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 600_000:
            return None
        out.append(round(v))
    return out


def _err(status, code, **headers):
    return JSONResponse({"error": code}, status_code=status, headers=headers)


def build(hub, verifier, static=STATIC):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        started = time.monotonic()
        if request.url.path == "/health":
            response = await call_next(request)
        else:
            raw = request.scope.get("raw_path") or request.url.path.encode()
            qs = request.scope.get("query_string") or b""
            path = raw.decode("latin-1") + ("?" + qs.decode("latin-1") if qs else "")
            user = verifier.check(request.method, path, {k.lower(): v for k, v in request.headers.items()})
            if user is None:
                response = _err(401, "unsigned")
            else:
                request.state.user = user
                response = await call_next(request)
        route = request.scope.get("route")
        log.info("%s %s %d %.0fms", request.method, getattr(route, "path", "-"), response.status_code,
                 (time.monotonic() - started) * 1000)
        return response

    @app.get("/health")
    def health():
        return JSONResponse({"ready": hub.ready, "busy": hub.busy()}, status_code=200 if hub.ready else 503)

    @app.get("/")
    @app.get("/{name}")
    def page(name: str = ""):
        if name not in PAGES:
            return _err(404, "not_found")
        file, media = PAGES[name]
        return FileResponse(static / file, media_type=media, headers={"cache-control": "no-cache"})

    @app.post("/api/worlds")
    def create(request: Request, body: dict):
        mode, prompt, image = body.get("mode"), (body.get("prompt") or "").strip(), body.get("image")
        if mode != "i2w" or not image:
            return _err(400, "bad_request")
        reason = moderation.check(prompt)
        if reason:
            return _err(400, reason)
        try:
            w = hub.reserve(request.state.user, mode)
        except Busy:
            return _err(503, "busy", **{"retry-after": "15"})
        try:
            png = firstframe.from_upload(image)
            global_prompt, enhanced = firstframe.describe(prompt)
            hub.begin(w, global_prompt, png)
        except firstframe.FirstFrameError as e:
            hub.drop(w, str(e))
            return _err(400, str(e))
        except Exception:
            log.exception("first frame failed")
            hub.drop(w)
            return _err(500, "failed")
        cfg = hub.cfg
        return {"id": w.id, "enhanced": enhanced, "first_frame": firstframe.preview(png),
                "fps": hub.fps, "lag_seconds": hub.lag_seconds,
                "segment_seconds": cfg.frames_per_block / cfg.out_fps, "max_seconds": cfg.max_seconds,
                "mse": cfg.page_mse}

    @app.post("/api/worlds/{wid}/segments")
    def segments(request: Request, wid: str, body: dict):
        prompts = body.get("prompts") or []
        if not isinstance(prompts, list) or len(prompts) > MAX_PROMPTS:
            return _err(400, "bad_request")
        clean = []
        for p in prompts:
            kind, text = (p or {}).get("kind"), ((p or {}).get("text") or "").strip()
            if kind not in KINDS or not text:
                return _err(400, "bad_request")
            reason = moderation.check(text)
            if reason:
                return _err(400, reason)
            clean.append({"kind": kind, "text": text})
        stats = _page_stats(body.get("stats"))
        if stats:
            log.info("page clips %d stalls %d stall %dms max %dms fetch %dms post %dms", *stats)
        try:
            return hub.segment(request.state.user, wid, clean)
        except NotFound:
            return _err(404, "not_found")
        except RuntimeError:
            return _err(500, "failed")

    @app.post("/api/worlds/{wid}/end")
    def end(request: Request, wid: str):
        try:
            return hub.end(request.state.user, wid)
        except NotFound:
            return _err(404, "not_found")
        except RuntimeError:
            return _err(500, "failed")

    @app.get("/api/worlds/{wid}/clips/{name}")
    def clip(request: Request, wid: str, name: str):
        return _file(request, wid, name)

    @app.get("/api/worlds/{wid}/video.mp4")
    def video(request: Request, wid: str):
        return _file(request, wid, "video.mp4", download=True)

    def _file(request, wid, name, download=False):
        try:
            path = hub.file(request.state.user, wid, name)
        except NotFound:
            return _err(404, "not_found")
        headers = {"cache-control": "private, max-age=1800"}
        if download:
            headers["content-disposition"] = 'attachment; filename="world.mp4"'
        return FileResponse(path, media_type="video/mp4", headers=headers)

    @app.exception_handler(404)
    async def missing(request, exc):
        return _err(404, "not_found")

    return app
