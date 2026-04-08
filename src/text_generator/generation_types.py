from dataclasses import dataclass
from typing import Optional, Dict, Any


@dataclass(frozen=True)
class GenerateRequest:
    contact_id: int
    name: str
    style: str
    channel: str = "telegram"
    holiday_id: str = "birthday"
    holiday_name: str = "днём рождения"
    wishes: Optional[list[str]] = None
    signature: Optional[str] = None


@dataclass
class GenerateResult:
    template_id: int
    contact_id: int
    rendered_text: str
    grammar_score: Optional[float] = None  # 0..1 (или %)
    cache_hit: bool = False
    bleu: Optional[float] = None
    rouge: Optional[Dict[str, float]] = None
    meta: Optional[Dict[str, Any]] = None
