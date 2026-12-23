from decimal import Decimal

from app.core.config import Settings
from app.llm.base import LLMResponse


def estimate_cost(response: LLMResponse, settings: Settings, provider: str) -> Decimal | None:
    """Cost at the configured prices, or None if a price or a token count is unknown."""
    input_price = settings.llm_input_price_per_million
    output_price = settings.llm_output_price_per_million
    if provider == "groq":
        input_price = settings.groq_input_price_per_million
        output_price = settings.groq_output_price_per_million
    if (
        input_price is None
        or output_price is None
        or response.input_tokens is None
        or response.output_tokens is None
    ):
        return None
    total = response.input_tokens * input_price + response.output_tokens * output_price
    return total / 1_000_000
