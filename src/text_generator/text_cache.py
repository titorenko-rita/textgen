import hashlib
import json
import os

class TextCache:
    def __init__(self, cache_file="cache.json"):
        self.cache_file = cache_file
        self.cache = self._load_cache()

    def _load_cache(self):
        if os.path.exists(self.cache_file):
            try:
                with open(self.cache_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except json.JSONDecodeError:
                return {}
        return {}

    def _save_cache(self):
        with open(self.cache_file, "w", encoding="utf-8") as f:
            json.dump(self.cache, f, ensure_ascii=False, indent=2)

    # ✅ добавили engine в ключ
    def _make_key(
        self,
        *,
        contact_id,
        holiday_id,
        style,
        template_id,
        template_version,
        name,
        wish_phrase,
        engine="template",   # "template" | "llm"
    ):
        raw = f"{engine}|{contact_id}|{holiday_id}|{style}|{template_id}|v{template_version}|{name}|{wish_phrase}"
        return hashlib.md5(raw.encode("utf-8")).hexdigest()

    def get(self, **kwargs):
        key = self._make_key(**kwargs)
        return self.cache.get(key)

    def set(self, text: str, **kwargs):
        key = self._make_key(**kwargs)
        self.cache[key] = text
        self._save_cache()
