"""Prompts to ABot's action keys and to the local text condition.

Iris reads eight keys per block: W/A/S/D move, I/K tilt the view up and down, J/L turn it. The keys a prompt
names stay held until another prompt names keys; a prompt that says stop releases them. Everything a prompt says
besides motion goes into the 128-token local description, one line per kind, latest wins. The page's keypad sends
the keys themselves (read_keys, Steering.hold); the text kinds stay for older pages.
"""
import re

CJK = re.compile(r"[\u3400-\u9fff]")

# Specific phrases first: "左转" must not also read as a step to the left.
RULES = (
    ("stop", r"停下|停住|停止|站住|别动|不动|stop|stand still|hold still|halt"),
    ("J", r"左转|向左转|往左转|朝左转|向左看|往左看|turns? left|turning left|look(?:s|ing)? left|pan left"),
    ("L", r"右转|向右转|往右转|朝右转|向右看|往右看|turns? right|turning right|look(?:s|ing)? right|pan right"),
    ("A", r"左移|向左走|往左走|左平移|向左移|strafe left|steps? left|moves? left|sidestep left"),
    ("D", r"右移|向右走|往右走|右平移|向右移|strafe right|steps? right|moves? right|sidestep right"),
    ("I", r"抬头|向上看|往上看|仰望|仰视|look(?:s|ing)? up|tilts? up"),
    ("K", r"低头|向下看|往下看|俯视|look(?:s|ing)? down|tilts? down"),
    ("S", r"后退|倒退|往回走|向后走|往后走|back(?:s|ing)? up|backwards?|retreat|step back"),
    ("W", r"前进|往前|向前|继续走|走向|走进|走过|走到|穿过|forward|ahead|walk|advance|go on|keep going|move on"),
)
COMPILED = tuple((key, re.compile(pattern, re.I)) for key, pattern in RULES)
LABELS = {
    "zh": {"stop": "停下", "W": "前进", "S": "后退", "A": "左移", "D": "右移", "I": "抬头", "K": "低头",
           "J": "左转", "L": "右转"},
    "en": {"stop": "stop", "W": "forward", "S": "back", "A": "step left", "D": "step right", "I": "look up",
           "K": "look down", "J": "turn left", "L": "turn right"},
}
OPPOSITE = {"W": "S", "S": "W", "A": "D", "D": "A", "I": "K", "K": "I", "J": "L", "L": "J"}
KINDS = ("object", "action", "style", "scene", "camera")
DEFAULT_KEYS = ("W",)
LOCAL_CHARS = 360


def lang_of(text):
    return "zh" if CJK.search(text or "") else "en"


def read_motion(text):
    """Keys named in text, in rule order; ("stop",) for a stop; () for none. Opposites keep the first."""
    found = []
    for key, pattern in COMPILED:
        if pattern.search(text):
            if key == "stop":
                return ("stop",)
            if OPPOSITE[key] not in found:
                found.append(key)
    return tuple(found)


def read_keys(keys):
    """The keys the page's keypad holds, as a tuple; ValueError unless at most two keys, none twice, no opposites."""
    if not isinstance(keys, list) or len(keys) > 2:
        raise ValueError(keys)
    for i, k in enumerate(keys):
        if not isinstance(k, str) or k not in OPPOSITE or OPPOSITE[k] in keys or k in keys[:i]:
            raise ValueError(keys)
    return tuple(keys)


def labels(keys, lang):
    return [LABELS[lang][k] for k in keys]


class Steering:
    """What the next block is conditioned on: held keys and the per-kind lines of the local description."""

    def __init__(self):
        self.keys = DEFAULT_KEYS
        self.lines = {}

    def apply(self, kind, text):
        """Takes one prompt; answers the motion labels it set (empty when it named none)."""
        if kind not in KINDS:
            raise ValueError(kind)
        motion = read_motion(text)
        if motion == ("stop",):
            self.keys = ()
        elif motion:
            self.keys = motion
        if kind != "camera" or not motion:
            self.lines[kind] = text
        return labels(motion, lang_of(text))

    def hold(self, keys):
        """Takes the keypad's keys (read_keys) as they are; answers them. The local description stays."""
        self.keys = keys
        return list(keys)

    def local(self):
        text = "; ".join(self.lines[k] for k in KINDS if k in self.lines)
        return text[:LOCAL_CHARS]
