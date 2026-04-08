import re

BLACKLIST = ["идиот", "дурак", "чертов", "блин", "паразит", "глупый"]

def contains_blacklist(text: str):
    lower = text.lower()
    for w in BLACKLIST:
        # границы слова на кириллице работают не идеально, но лучше чем "in"
        if re.search(rf"(^|[^а-яё]){re.escape(w)}([^а-яё]|$)", lower):
            return w
    return None
