from __future__ import annotations

from dataclasses import dataclass

from .generation_types import GenerateRequest
from .llm_client import LLMClient


@dataclass
class LLMGeneratorResult:
    rendered_text: str
    used_model: str
    cache_hit: bool = False


class LLMGenerator:
    """
    Превращает GenerateRequest в prompt и дергает LLMClient.
    """

    def __init__(self, client: LLMClient, model: str = "deepseek-chat") -> None:
        self.client = client
        self.model = model

    def _build_messages(self, req: GenerateRequest) -> list[dict[str, str]]:
        # минимальный системный промпт
        system = (
            "Ты помощник, который пишет короткие поздравления на русском. "
            "Тон зависит от style: business/official/friendly. "
            "Канал зависит от channel: telegram/email/sms. "
            "Без лишних смайлов, без воды."
        )

        # user промпт
        user = (
            f"Сгенерируй поздравление.\n"
            f"Имя: {req.name}\n"
            f"Повод: {req.holiday_name}\n"
            f"Стиль: {req.style}\n"
            f"Канал: {req.channel}\n"
            f"Пожелания: {', '.join(req.wishes or [])}\n"
            f"Ограничения: 1-2 предложения, без кавычек, без списков."
        )

        return [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]

    async def generate(self, req: GenerateRequest) -> LLMGeneratorResult:
        messages = self._build_messages(req)
        r = await self.client.chat_completions(
            model=self.model,
            messages=messages,
            temperature=0.6,
            max_tokens=200,
        )
        return LLMGeneratorResult(
            rendered_text=r.content,
            used_model=self.model,
            cache_hit=False,
        )