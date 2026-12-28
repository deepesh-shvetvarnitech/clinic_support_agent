import re
from dataclasses import dataclass


@dataclass(frozen=True)
class LeadQualificationResult:
    qualifies: bool
    enquiry_type: str | None
    reason: str


_PRICING_PATTERNS = (
    r"\b(price|prices|pricing|cost|costs|how much|fee|fees|quote|quotation)\b",
    r"\b(preço|preços|valor|valores|quanto custa|quanto é|orçamento)\b",
)

_CONSULTATION_PATTERNS = (
    r"\b(consultation|appointment|book|booking|schedule|reserve|reservation)\b",
    r"\b(consulta|consultar|agendar|marcar|horário|avaliação|avaliação inicial)\b",
)

_HUMAN_CONTACT_PATTERNS = (
    r"\b(speak to|talk to|contact|call me|human|staff|team|receptionist|"
    r"real person|someone from the clinic)\b",
    r"\b(falar com|conversar com|entrar em contato|me ligue|ligar para mim|"
    r"atendente|equipe|recepção|pessoa real)\b",
)

# Explicit rejection or negative intent.
_NEGATIVE_PATTERNS = (
    r"\b(?:i\s+)?(?:do not|don't|dont)\s+want\s+to\s+"
    r"(?:book|schedule|reserve|make an appointment)\b",
    r"\b(?:i\s+)?(?:do not|don't|dont)\s+want\s+"
    r"(?:a\s+)?(?:consultation|appointment|booking)\b",
    r"\b(?:i\s+)?(?:am not interested in|not interested in)\s+"
    r"(?:the\s+)?(?:price|pricing|cost|fees?)\b",
    r"\b(?:please\s+)?(?:do not|don't|dont)\s+call\s+me\b",
    r"\b(?:não|nao)\s+quero\s+(?:agendar|marcar|reservar)\b",
    r"\b(?:não|nao)\s+quero\s+(?:saber\s+)?"
    r"(?:o\s+)?(?:preço|precos|preços|valor|valores)\b",
    r"\b(?:não|nao)\s+quero\s+(?:uma\s+)?"
    r"(?:consulta|avaliação|avaliacao)\b",
)


def _matches_any(text: str, patterns: tuple[str, ...]) -> bool:
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)


def classify_customer_enquiry(message: str) -> LeadQualificationResult:
    """Classify explicit commercial or contact enquiries.

    General treatment questions and explicit negative intentions
    are not qualified. This function never creates a Lead or draft.
    """
    normalized = " ".join((message or "").strip().lower().split())

    if not normalized:
        return LeadQualificationResult(
            qualifies=False,
            enquiry_type=None,
            reason="empty_message",
        )

    # Reject explicit negative intentions before checking keywords.
    if _matches_any(normalized, _NEGATIVE_PATTERNS):
        return LeadQualificationResult(
            qualifies=False,
            enquiry_type=None,
            reason="negative_enquiry_intent",
        )

    # Human contact has priority when multiple intents are present.
    if _matches_any(normalized, _HUMAN_CONTACT_PATTERNS):
        return LeadQualificationResult(
            qualifies=True,
            enquiry_type="human_contact",
            reason="customer_requested_human_contact",
        )

    if _matches_any(normalized, _CONSULTATION_PATTERNS):
        return LeadQualificationResult(
            qualifies=True,
            enquiry_type="consultation",
            reason="customer_requested_consultation_or_booking",
        )

    if _matches_any(normalized, _PRICING_PATTERNS):
        return LeadQualificationResult(
            qualifies=True,
            enquiry_type="pricing",
            reason="customer_asked_about_price_or_cost",
        )

    return LeadQualificationResult(
        qualifies=False,
        enquiry_type=None,
        reason="no_qualified_enquiry_intent",
    )
