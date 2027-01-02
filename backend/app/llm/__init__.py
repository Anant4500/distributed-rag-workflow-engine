"""Language model providers behind one small interface (see ADR 0008).

The rest of the app imports only from here and never knows which provider is in use. To add one,
write an adapter with a `generate` method and register it in `create_provider`.
"""

from functools import lru_cache

from app.core.config import Settings, get_settings
from app.llm.base import LLMError, LLMProvider, LLMRequest, LLMResponse
from app.llm.cost import estimate_cost
from app.llm.fake import FakeProvider
from app.llm.gemini import GeminiProvider
from app.llm.groq import GroqProvider

__all__ = [
    "LLMError",
    "LLMProvider",
    "LLMRequest",
    "LLMResponse",
    "create_provider",
    "create_second_provider",
    "estimate_cost",
    "get_llm",
    "get_second_llm",
    "is_any_external",
]


def create_provider(settings: Settings) -> LLMProvider:
    return _create(settings.llm_provider, "LLM_PROVIDER", settings)


def create_second_provider(settings: Settings) -> LLMProvider | None:
    """For harder questions, and the backup of the main one. None if there is only one.

    In test mode there is never a second one, whatever the settings say: nothing may be sent.
    """
    if settings.llm_provider == "fake" or settings.llm_second_provider == "none":
        return None
    if settings.llm_second_provider == settings.llm_provider:
        raise RuntimeError("LLM_SECOND_PROVIDER must be another provider than LLM_PROVIDER")
    return _create(settings.llm_second_provider, "LLM_SECOND_PROVIDER", settings)


def is_any_external(model: LLMProvider, backup: LLMProvider | None) -> bool:
    """Whether a question for these two can leave our servers. Then BOTH get only documents with
    consent, because nobody knows in advance which one will answer."""
    return model.is_external or (backup is not None and backup.is_external)


def _create(name: str, setting: str, settings: Settings) -> LLMProvider:
    if name == "gemini":
        if settings.llm_api_key is None:
            raise RuntimeError(f"LLM_API_KEY is required when {setting}=gemini")
        return GeminiProvider(
            model=settings.llm_model,
            api_key=settings.llm_api_key.get_secret_value(),
            timeout_seconds=settings.llm_timeout_seconds,
            thinking_level=settings.llm_thinking_level,
        )
    if name == "groq":
        if settings.groq_api_key is None:
            raise RuntimeError(f"GROQ_API_KEY is required when {setting}=groq")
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


@lru_cache
def get_second_llm() -> LLMProvider | None:
    """FastAPI dependency: the provider chosen by LLM_SECOND_PROVIDER, if any."""
    return create_second_provider(get_settings())
