from app.core.config import settings
from app.providers import GeminiProvider


def get_llm_provider():
    """Return the configured LLM provider."""

    provider_name = settings.llm_provider.lower()

    if provider_name == "gemini":
        return GeminiProvider()

    raise ValueError(
        f"Unsupported LLM provider: {provider_name}"
    )