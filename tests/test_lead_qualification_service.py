import pytest

from app.services.lead_qualification_service import (
    classify_customer_enquiry,
)


@pytest.mark.parametrize(
    ("message", "expected_type"),
    [
        ("What is the price of treatment?", "pricing"),
        ("How much does the treatment cost?", "pricing"),
        ("I want to book an appointment.", "consultation"),
        ("Can I schedule a consultation?", "consultation"),
        ("I want to speak to a real person.", "human_contact"),
        ("Please call me from the clinic.", "human_contact"),
        ("Qual é o preço do tratamento?", "pricing"),
        ("Quero agendar uma consulta.", "consultation"),
        ("Quero falar com a equipe da clínica.", "human_contact"),
    ],
)
def test_qualified_enquiries(message, expected_type):
    result = classify_customer_enquiry(message)

    assert result.qualifies is True
    assert result.enquiry_type == expected_type
    assert result.reason


def test_human_contact_has_priority_over_other_intents():
    result = classify_customer_enquiry(
        "What is the price? I want to speak to someone."
    )

    assert result.qualifies is True
    assert result.enquiry_type == "human_contact"


@pytest.mark.parametrize(
    "message",
    [
        "What are the benefits of this treatment?",
        "How does this treatment work?",
        "Tell me about skincare.",
        "What are the side effects?",
    ],
)
def test_general_treatment_questions_are_not_qualified(message):
    result = classify_customer_enquiry(message)

    assert result.qualifies is False
    assert result.enquiry_type is None
    assert result.reason == "no_qualified_enquiry_intent"


@pytest.mark.parametrize("message", ["", "   ", "\n\t", None])
def test_empty_messages_are_not_qualified(message):
    result = classify_customer_enquiry(message)

    assert result.qualifies is False
    assert result.enquiry_type is None
    assert result.reason == "empty_message"


def test_message_is_normalized_before_classification():
    result = classify_customer_enquiry(
        "   WHAT   IS   THE   PRICE   ?   "
    )

    assert result.qualifies is True
    assert result.enquiry_type == "pricing"

@pytest.mark.parametrize(
    "message",
    [
        "I don't want to book an appointment.",
        "I am not interested in pricing.",
        "Please don't call me.",
        "I do not want a consultation.",
        "Não quero agendar uma consulta.",
        "Não quero saber o preço.",
    ],
)
def test_negative_enquiry_intents_are_not_qualified(message):
    result = classify_customer_enquiry(message)

    assert result.qualifies is False
    assert result.enquiry_type is None
