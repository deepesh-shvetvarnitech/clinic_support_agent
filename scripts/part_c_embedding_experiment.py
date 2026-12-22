import asyncio
import math

from app.core.config import settings
from app.providers.gemini_embedding_provider import GeminiEmbeddingProvider

DOCUMENTS = {
    "PT": (
        "A clinica oferece consultas medicas mediante agendamento previo. "
        "Os pacientes devem chegar alguns minutos antes da consulta."
    ),
    "EN": (
        "The clinic provides medical appointments by prior scheduling. "
        "Patients should arrive a few minutes before their appointment."
    ),
}

QUERIES = {
    "PT": "Como posso agendar uma consulta medica?",
    "EN": "How can I schedule a medical appointment?",
    "PT_EN": "How early should patients arrive before an appointment?",
    "EN_PT": "Quanto tempo antes da consulta devo chegar?",
}


def cosine_similarity(vector_a, vector_b):
    dot_product = sum(a * b for a, b in zip(vector_a, vector_b, strict=True))

    norm_a = math.sqrt(sum(a * a for a in vector_a))
    norm_b = math.sqrt(sum(b * b for b in vector_b))

    if norm_a == 0 or norm_b == 0:
        raise ValueError("Cannot calculate similarity for zero vectors.")

    return dot_product / (norm_a * norm_b)


async def main():
    provider = GeminiEmbeddingProvider()

    print("\nPART C - GEMINI EMBEDDING EXPERIMENT")
    print("Model:", settings.gemini_embedding_model)
    print("Configured dimensions:", settings.gemini_embedding_output_dimensionality)

    document_vectors = {}

    for language, text in DOCUMENTS.items():
        document_vectors[language] = await provider.embed_document(text)

    query_vectors = {}

    for language, text in QUERIES.items():
        query_vectors[language] = await provider.embed_query(text)

    all_vectors = list(document_vectors.values()) + list(query_vectors.values())

    dimensions_valid = all(
        len(vector) == settings.gemini_embedding_output_dimensionality
        and all(math.isfinite(value) for value in vector)
        for vector in all_vectors
    )

    print("\nVECTOR VALIDATION")
    print("All vectors valid:", dimensions_valid)

    if not dimensions_valid:
        raise ValueError("Embedding vector validation failed.")

    print("\nCOSINE SIMILARITY RESULTS")
    print(f"{'QUERY':<12}{'PT DOCUMENT':<18}{'EN DOCUMENT':<18}")
    print("-" * 48)

    for query_name, query_vector in query_vectors.items():
        pt_score = cosine_similarity(
            query_vector,
            document_vectors["PT"],
        )

        en_score = cosine_similarity(
            query_vector,
            document_vectors["EN"],
        )

        print(f"{query_name:<12}{pt_score:<18.4f}{en_score:<18.4f}")

    print("-" * 48)
    print("Embedding experiment completed.")
    print("No database changes were made.")


if __name__ == "__main__":
    asyncio.run(main())
