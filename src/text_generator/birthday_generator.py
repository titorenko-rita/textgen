import os
import pymorphy3
import language_tool_python
import hashlib

from .template_blacklist import contains_blacklist
from .text_cache import TextCache
from .metrics_tracker import MetricsTracker
from .metrics_utils import compute_bleu, compute_rouge
from .generation_types import GenerateRequest, GenerateResult
from .template_model import Template


class BirthdayGenerator:
    def __init__(self):
        print("📂 Текущая рабочая директория:", os.getcwd())
        self.morph = pymorphy3.MorphAnalyzer()
        self.tool = language_tool_python.LanguageTool("ru")
        self.cache = TextCache()
        self.metrics = MetricsTracker()

    def _mask_placeholders_for_grammar(self, text: str, values_to_protect: list[str]) -> tuple[str, dict[str, str]]:
        token_map: dict[str, str] = {}
        temp = text
        for i, val in enumerate(sorted(set(values_to_protect), key=len, reverse=True)):
            if not val:
                continue
            token = f"__TW_TOKEN_{i}__"
            token_map[token] = val
            temp = temp.replace(val, token)
        return temp, token_map

    def check_grammar(self, text: str, protected_values: list[str] | None = None):
        protected_values = protected_values or []
        masked, token_map = self._mask_placeholders_for_grammar(text, protected_values)

        matches = self.tool.check(masked)
        corrected = language_tool_python.utils.correct(masked, matches)

        for token, real in token_map.items():
            corrected = corrected.replace(token, real)

        words = max(1, len(corrected.split()))
        grammar_score = max(0.0, 1.0 - (len(matches) / words))
        return corrected, matches, round(grammar_score, 4)

    def get_name_case(self, name: str, case: str = "nomn") -> str:
        try:
            parsed = self.morph.parse(name)[0]
            inflected = parsed.inflect({case})
            return inflected.word.capitalize() if inflected else name
        except Exception:
            return name

    def pick_wish_deterministic(self, contact_id: int, template_id: int, wishes: list[str]) -> str:
        if not wishes:
            return ""
        raw = f"{contact_id}:{template_id}".encode("utf-8")
        idx = int(hashlib.md5(raw).hexdigest(), 16) % len(wishes)
        return wishes[idx]

    def render(self, template: Template, req: GenerateRequest) -> GenerateResult:
        wishes = req.wishes or ["счастья", "здоровья", "успехов"]

        CASE_MAP = {
            "Nominative": "nomn",
            "Genitive": "gent",
            "Dative": "datv",
            "Accusative": "accs",
            "Instrumental": "ablt",
            "Prepositional": "loct",
        }

        case = CASE_MAP.get(template.case, "nomn")
        if not case:
            t = template.body_text
            if "{name_wish}" in t or "{name_accs}" in t:
                case = "accs"
            elif "{name_datv}" in t:
                case = "datv"
            elif "{name_gen}" in t:
                case = "gent"
            else:
                case = "nomn"

        name_in_case = self.get_name_case(req.name, case)
        wish_phrase = self.pick_wish_deterministic(req.contact_id, template.id, wishes)

        cached = self.cache.get(
            engine="template",
            contact_id=req.contact_id,
            holiday_id=req.holiday_id,
            style=req.style,
            template_id=template.id,
            template_version=template.version,
            name=req.name,
            wish_phrase=wish_phrase,
        )
        if cached:
            self.metrics.update(template_id=template.id, text=cached, contact_id=req.contact_id, version=template.version)
            return GenerateResult(
                template_id=template.id,
                contact_id=req.contact_id,
                rendered_text=cached,
                grammar_score=None,
                cache_hit=True,
                bleu=None,
                rouge=None,
                meta={"engine": "template", "template_version": template.version, "case": case},
            )

        text = template.body_text.format(
            name=req.name,
            name_wish=name_in_case if case == "accs" else req.name,
            name_accs=name_in_case if case == "accs" else req.name,
            name_datv=name_in_case if case == "datv" else req.name,
            name_gen=name_in_case if case == "gent" else req.name,
            name_nomn=name_in_case if case == "nomn" else req.name,
            holiday=req.holiday_name,
            wish_phrase=wish_phrase,
            wish=wish_phrase,
        )

        bad = contains_blacklist(text)
        if bad:
            raise ValueError(f"Запрещённое слово: '{bad}'. Нужна переформулировка.")

        corrected_text, matches, grammar_score = self.check_grammar(text, protected_values=[req.name, name_in_case])

        bleu = compute_bleu(template.body_text, corrected_text)
        rouge = compute_rouge(template.body_text, corrected_text)

        self.metrics.update(
            template_id=template.id,
            text=corrected_text,
            contact_id=req.contact_id,
            version=template.version,
            bleu=bleu,
            rouge=rouge,
        )

        self.cache.set(
            engine="template",
            text=corrected_text,
            contact_id=req.contact_id,
            holiday_id=req.holiday_id,
            style=req.style,
            template_id=template.id,
            template_version=template.version,
            name=req.name,
            wish_phrase=wish_phrase,
        )

        return GenerateResult(
            template_id=template.id,
            contact_id=req.contact_id,
            rendered_text=corrected_text,
            grammar_score=grammar_score,
            cache_hit=False,
            bleu=bleu,
            rouge=rouge,
            meta={
                "engine": "template",
                "template_version": template.version,
                "case": case,
                "grammar_errors": len(matches),
            },
        )
