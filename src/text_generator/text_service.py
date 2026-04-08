from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from .db_template_loader import DBTemplateLoader
from .birthday_generator import BirthdayGenerator
from .generation_types import GenerateRequest

from .llm_client import LLMClient
from .llm_generator import LLMGenerator


@dataclass
class TextServiceResult:
    rendered_text: str
    used_model: str                 # "deepseek-chat" или "templates"
    template_id: Optional[int] = None
    grammar_score: Optional[float] = None   # 0..1 (если есть)
    cache_hit: bool = False


class TextService:
    """
    Единая точка: сначала пытаемся LLM (если есть ключ),
    при ошибке/отсутствии ключа — fallback на templates из БД.
    """

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def _generate_templates(self, req: GenerateRequest) -> TextServiceResult:
        loader = DBTemplateLoader(self.session)
        template = await loader.get_template(
            style=req.style,
            channel=req.channel,
            category=req.holiday_id,   # birthday/holiday
            language="ru",
        )
        if not template:
            raise RuntimeError(
                f"Не найден шаблон: style={req.style}, channel={req.channel}, category={req.holiday_id}"
            )

        generator = BirthdayGenerator()
        res = generator.render(template, req)

        return TextServiceResult(
            rendered_text=res.rendered_text,
            used_model="templates",
            template_id=int(res.template_id) if res.template_id else None,
            grammar_score=res.grammar_score,  # 0..1
            cache_hit=bool(getattr(res, "cache_hit", False)),
        )

    async def _generate_llm(self, req: GenerateRequest) -> TextServiceResult:
        client = LLMClient.from_env()
        if not client:
            raise RuntimeError("DEEPSEEK_API_KEY не задан (env пустой)")

        gen = LLMGenerator(client, model=os.environ.get("DEEPSEEK_MODEL", "deepseek-chat"))
        llm_res = await gen.generate(req)

        return TextServiceResult(
            rendered_text=llm_res.rendered_text,
            used_model=llm_res.used_model,
            template_id=None,
            grammar_score=None,
            cache_hit=llm_res.cache_hit,
        )

    async def generate(self, req: GenerateRequest) -> TextServiceResult:
        try:
            return await self._generate_llm(req)
        except Exception as e:
            if os.environ.get("TEXTGEN_LLM_DEBUG", "0") == "1":
                print(f"[LLM FAIL] {type(e).__name__}: {e}", file=sys.stderr)
            return await self._generate_templates(req)