import re
import unicodedata

PORTUGUESE_WORDS = {
    "ola",
    "oi",
    "voce",
    "voces",
    "nao",
    "sim",
    "obrigado",
    "obrigada",
    "por",
    "favor",
    "como",
    "qual",
    "quais",
    "quanto",
    "quando",
    "onde",
    "porque",
    "preciso",
    "quero",
    "gostaria",
    "tenho",
    "meu",
    "minha",
    "uma",
    "para",
    "com",
    "consulta",
    "clinica",
    "preco",
    "horario",
    "ajuda",
    "bom",
    "dia",
    "tarde",
    "noite",
    "bem",
    "tratamento",
}

ENGLISH_WORDS = {
    "hello",
    "hi",
    "hey",
    "yes",
    "no",
    "please",
    "thank",
    "you",
    "what",
    "when",
    "where",
    "how",
    "which",
    "need",
    "want",
    "would",
    "like",
    "have",
    "my",
    "your",
    "the",
    "is",
    "are",
    "can",
    "could",
    "help",
    "clinic",
    "price",
    "appointment",
    "treatment",
    "schedule",
    "good",
    "morning",
    "afternoon",
    "evening",
}


def _normalize_text(text: str) -> str:
    """Normalize text for language detection."""
    normalized = unicodedata.normalize("NFKD", text.lower())
    return "".join(
        character for character in normalized if not unicodedata.combining(character)
    )


def detect_language(text: str) -> str:
    """Detect Brazilian Portuguese or English."""

    normalized_text = _normalize_text(text)
    words = set(re.findall(r"\b[a-z]+\b", normalized_text))

    portuguese_score = len(words & PORTUGUESE_WORDS)
    english_score = len(words & ENGLISH_WORDS)

    if portuguese_score > english_score:
        return "pt-BR"

    if english_score > portuguese_score:
        return "en"

    # Portuguese is the clinic's configured default for ambiguous text.
    return "pt-BR"
