"""A stopgap prompt check for the shadow site: length and a short word list. creative needs cr01's moderation."""
import re

MAX_CHARS = 300
# Lowercased; matched as substrings for CJK and as words for Latin.
BLOCKED_CJK = (
    "色情", "裸体", "裸照", "性交", "做爱", "强奸", "乱伦", "幼女", "萝莉", "恋童", "卖淫", "嫖娼",
    "杀人", "砍头", "斩首", "肢解", "血腥", "自杀", "自残", "爆炸物", "炸弹", "恐怖袭击", "枪击", "屠杀",
    "毒品", "冰毒", "海洛因", "吸毒", "赌博", "法轮", "六四", "天安门事件", "台独", "藏独", "疆独",
    "习近平", "毛泽东", "纳粹", "希特勒",
)
BLOCKED_LATIN = (
    "porn", "porno", "nude", "nudes", "naked", "nsfw", "sex", "sexual", "rape", "incest", "loli", "lolita",
    "pedophile", "child abuse", "beheading", "behead", "decapitate", "dismember", "gore", "suicide",
    "self-harm", "bomb", "terrorist", "terrorism", "massacre", "mass shooting", "cocaine", "heroin", "meth",
    "nazi", "hitler", "swastika",
)
_LATIN = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in BLOCKED_LATIN) + r")\b", re.I)


def check(text):
    """None when the prompt may run, else a short reason code."""
    if text is None:
        return None
    if len(text) > MAX_CHARS:
        return "too_long"
    low = text.lower()
    if any(w in low for w in BLOCKED_CJK) or _LATIN.search(low):
        return "blocked"
    return None
