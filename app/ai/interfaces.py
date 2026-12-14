
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class LLMResult:
    """Standard response returned by every LLM provider."""

    content: str
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class LLMProvider(Protocol):
    """Common interface for all LLM providers."""

    async def generate_response(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.2,
    ) -> LLMResult:
        """Generate an AI response from the supplied messages."""
        ...
