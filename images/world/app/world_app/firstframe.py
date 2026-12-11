"""The first frame (the uploaded picture, fitted to Iris's 1280x704) and the descriptions the world starts from."""
import base64
import io
import re

from PIL import Image, ImageOps

from world_app.motion import lang_of

WIDTH, HEIGHT = 1280, 704
MAX_UPLOAD = 2_000_000
DATA_URL = re.compile(r"^data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=\s]+)$")

VIEW = {"zh": "第一人称，镜头缓慢前进", "en": "First person, the camera moves slowly forward"}
SUBJECT = {"zh": "你（第一人称的探索者）", "en": "You, a first-person explorer"}
GLOBAL = {
    "zh": "{env}。第一人称视角，镜头平稳地在场景中移动，画面连续自然。",
    "en": "{env}. First-person view, the camera moves smoothly through the scene, continuous and natural.",
}
DEFAULT_ENV = {"zh": "图片里的这个地方", "en": "The place in the picture"}


class FirstFrameError(Exception):
    pass


def from_upload(data_url):
    m = DATA_URL.match(data_url or "")
    if not m:
        raise FirstFrameError("bad_image")
    raw = base64.b64decode(m.group(2))
    if len(raw) > MAX_UPLOAD:
        raise FirstFrameError("bad_image")
    try:
        img = Image.open(io.BytesIO(raw))
        img.load()
    except Exception as e:
        raise FirstFrameError("bad_image") from e
    return _fit(img)


def describe(prompt):
    """(global prompt for Iris, the enhancement the page shows)."""
    lang = lang_of(prompt) if prompt else "zh"
    env = prompt.strip() if prompt else DEFAULT_ENV[lang]
    enhanced = {"subject": SUBJECT[lang], "environment": env, "view": VIEW[lang]}
    return GLOBAL[lang].format(env=env.rstrip("。.")), enhanced


def preview(png):
    """A small JPEG data URL of the first frame for the page (img-src allows data:): it shows only until the first
    clip plays, and it crosses the ~150 KB/s link before the page can show anything."""
    img = Image.open(io.BytesIO(png)).convert("RGB")
    img.thumbnail((640, 640))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=70)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def _fit(img):
    img = ImageOps.exif_transpose(img).convert("RGB")
    img = ImageOps.fit(img, (WIDTH, HEIGHT), method=Image.BICUBIC, centering=(0.5, 0.5))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()
