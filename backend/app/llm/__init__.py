"""Language model providers behind one small interface (see ADR 0008).

The rest of the app imports only from here and never knows which provider is in use. To add one,
write an adapter with a `generate` method and register it in `create_provider`.
"""

from functools import lru_cache

from app.core.config import Settings, get_settings
from app.llm.base import LLMError, LLMProvider, LLMRequest, LLMResponse
from app.llm.fake import FakeProvider
from app.llm.gemini import GeminiProvider
from app.llm.groq import GroqProvider

__all__ = [
    "LLMError",
    "LLMProvider",
    "LLMRequest",
    "LLMResponse",
    "create_provider",
    "get_llm",
]


def create_provider(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "gemini":
        if settings.llm_api_key is None:
            raise RuntimeError("LLM_API_KEY is required when LLM_PROVIDER=gemini")
        return GeminiProvider(
            model=settings.llm_model,
            api_key=settings.llm_api_key.get_secret_value(),
            timeout_seconds=settings.llm_timeout_seconds,
            thinking_level=settings.llm_thinking_level,
        )
    if settings.llm_provider == "groq":
        if settings.groq_api_key is None:
            raise RuntimeError("GROQ_API_KEY is required when LLM_PROVIDER=groq")
        return GroqProvider(
            model=settings.groq_model,
            api_key=settings.groq_api_key.get_secret_value(),
            timeout_seconds=settings.llm_timeout_seconds,
            reasoning_effort=settings.groq_reasoning_effort,
        )
    return FakeProvider()


@lru_cache
def get_llm() -> LLMProvider:
    """FastAPI dependency: the provider chosen by LLM_PROVIDER."""
    return create_provider(get_settings())
