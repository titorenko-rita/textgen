import re
from .template_blacklist import contains_blacklist  # у тебя уже есть :contentReference[oaicite:7]{index=7}

EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF]")

STYLE_LIMITS = {
    "friendly": 250,
    "business": 400,
    "official": 500,
}

def validate_llm_text(text: str, style: str) -> tuple[bool, str | None]:
    t = (text or "").strip()
    if not t:
        return False, "empty"

    limit = STYLE_LIMITS.get(style, 400)
    if len(t) > limit:
        return False, f"too_long>{limit}"

    bad = contains_blacklist(t)
    if bad:
        return False, f"blacklist:{bad}"

    if style in ("business", "official") and EMOJI_RE.search(t):
        return False, "emoji_forbidden"

    if style == "official":
        # мягкая проверка: не обязаловка, но полезно
        if not (t.lower().startswith("уважа") or t.lower().startswith("примите")):
            return False, "official_format"

    return True, None
