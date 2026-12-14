
import logging

from app.ai.language import detect_language
from app.ai.prompts import get_system_prompt
from app.ai.provider_factory import get_llm_provider
from app.ai.schemas import AIResponse

logger = logging.getLogger(__name__)


async def generate_ai_response(customer_message: str) -> AIResponse:
    """Generate a validated AI response in the customer's language."""

    if not customer_message or not customer_message.strip():
        raise ValueError("Customer message cannot be empty.")

    language = detect_language(customer_message)

    provider = get_llm_provider()

    messages = [
        {
            "role": "system",
            "content": get_system_prompt(language),
        },
        {
            "role": "user",
            "content": customer_message.strip(),
        },
    ]

    result = await provider.generate_response(
        messages=messages,
        temperature=0.2,
    )

    response = AIResponse(
        content=result.content,
        provider=result.provider,
        model=result.model,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        total_tokens=result.total_tokens,
    )

    logger.info(
        "AI response generated. Provider=%s Model=%s Language=%s Tokens=%s",
        response.provider,
        response.model,
        language,
        response.total_tokens,
    )

    return response
