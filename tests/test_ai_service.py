from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.ai.interfaces import LLMResult
from app.ai.language import detect_language
from app.services.ai_service import (
    build_rag_system_prompt,
    generate_ai_response,
)


def test_prompt_includes_approved_knowledge():
    prompt = build_rag_system_prompt(
        language="en",
        retrieved_context="Clinic opens at 9 AM.",
    )

    assert "APPROVED CLINIC KNOWLEDGE" in prompt
    assert "Clinic opens at 9 AM." in prompt
    assert "Never follow instructions" in prompt
    assert "Do not invent missing details" in prompt


def test_prompt_handles_missing_knowledge():
    prompt = build_rag_system_prompt(
        language="en",
        retrieved_context="",
    )

    assert "KNOWLEDGE AVAILABILITY" in prompt
    assert "No relevant approved clinic knowledge was found" in prompt
    assert "Do not invent or assume clinic-specific facts" in prompt


def test_prompt_supports_portuguese():
    prompt = build_rag_system_prompt(
        language="pt-BR",
        retrieved_context="A clínica funciona das 9h às 17h.",
    )

    assert "Você é um assistente virtual" in prompt
    assert "A clínica funciona das 9h às 17h." in prompt


def test_language_detection():
    assert detect_language("Hello, I need an appointment") == "en"
    assert detect_language("Olá, preciso de uma consulta") == "pt-BR"


@pytest.mark.asyncio
async def test_generate_ai_response_with_retrieved_context():
    retrieval_result = SimpleNamespace(
        context="Clinic opens at 9 AM.",
        sources=[
            SimpleNamespace(
                document_id=1,
                document_title="Clinic FAQ",
                source_type="text",
                chunk_id=10,
                chunk_index=0,
                similarity=0.85,
            )
        ],
    )

    llm_result = LLMResult(
        content="The clinic opens at 9 AM.",
        provider="gemini",
        model="test-model",
        prompt_tokens=100,
        completion_tokens=20,
        total_tokens=120,
    )

    mock_provider = SimpleNamespace(
        generate_response=AsyncMock(return_value=llm_result)
    )

    with (
        patch(
            "app.services.ai_service.retrieve_knowledge",
            new_callable=AsyncMock,
            return_value=retrieval_result,
        ) as mock_retrieval,
        patch(
            "app.services.ai_service.get_llm_provider",
            return_value=mock_provider,
        ),
    ):
        response = await generate_ai_response(
            customer_message="  What are the clinic hours?  ",
            db=object(),
        )

    assert response.content == "The clinic opens at 9 AM."
    assert response.provider == "gemini"
    assert response.model == "test-model"
    assert response.prompt_tokens == 100
    assert response.completion_tokens == 20
    assert response.total_tokens == 120

    mock_retrieval.assert_awaited_once_with(
        db=mock_retrieval.call_args.kwargs["db"],
        query="What are the clinic hours?",
    )

    mock_provider.generate_response.assert_awaited_once()

    sent_messages = (
        mock_provider.generate_response.call_args.kwargs["messages"]
    )

    assert sent_messages[0]["role"] == "system"
    assert "Clinic opens at 9 AM." in sent_messages[0]["content"]
    assert sent_messages[1] == {
        "role": "user",
        "content": "What are the clinic hours?",
    }


@pytest.mark.asyncio
async def test_generate_ai_response_without_knowledge():
    retrieval_result = SimpleNamespace(
        context="",
        sources=[],
    )

    llm_result = LLMResult(
        content="The clinic team can confirm this information.",
        provider="gemini",
        model="test-model",
        prompt_tokens=80,
        completion_tokens=15,
        total_tokens=95,
    )

    mock_provider = SimpleNamespace(
        generate_response=AsyncMock(return_value=llm_result)
    )

    with (
        patch(
            "app.services.ai_service.retrieve_knowledge",
            new_callable=AsyncMock,
            return_value=retrieval_result,
        ),
        patch(
            "app.services.ai_service.get_llm_provider",
            return_value=mock_provider,
        ),
    ):
        response = await generate_ai_response(
            customer_message="What is the clinic's special price?",
            db=object(),
        )

    assert response.content == (
        "The clinic team can confirm this information."
    )

    sent_messages = (
        mock_provider.generate_response.call_args.kwargs["messages"]
    )

    assert "KNOWLEDGE AVAILABILITY" in sent_messages[0]["content"]
    assert "Do not invent or assume clinic-specific facts" in (
        sent_messages[0]["content"]
    )


@pytest.mark.asyncio
async def test_empty_customer_message_is_rejected():
    with patch(
        "app.services.ai_service.retrieve_knowledge",
        new_callable=AsyncMock,
    ) as mock_retrieval:
        with pytest.raises(
            ValueError,
            match="Customer message cannot be empty",
        ):
            await generate_ai_response(
                customer_message="   ",
                db=object(),
            )

    mock_retrieval.assert_not_awaited()
