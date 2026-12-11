"""Centralized AI prompt loader for text-based prompt templates."""

from functools import lru_cache
from pathlib import Path

_TEMPLATES_DIR = Path(__file__).resolve().parent / 'templates'


@lru_cache(maxsize=None)
def load_prompt_template(relative_path: str) -> str:
    """Load a prompt template from core/ai_prompts/templates/*.txt."""
    template_path = _TEMPLATES_DIR / relative_path
    return template_path.read_text(encoding='utf-8').strip()
