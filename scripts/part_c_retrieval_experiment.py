import asyncio
import math

from app.core.config import settings
from app.providers.gemini_embedding_provider import GeminiEmbeddingProvider

DOCUMENTS = [
    {
        "id": "D1",
        "language": "PT",
        "content": (
            "A clinica oferece consultas mediante agendamento previo. "
            "Os pacientes devem marcar um horario antes da visita."
        ),
    },
    {
        "id": "D2",
        "language": "EN",
        "content": (
            "The clinic provides medical appointments by prior scheduling. "
            "Patients must book a time before visiting."
        ),
    },
    {
        "id": "D3",
        "language": "PT",
        "content": (
            "Os pacientes devem chegar quinze minutos antes da consulta "
            "para realizar o cadastro na recepcao."
        ),
    },
    {
        "id": "D4",
        "language": "EN",
        "content": (
            "Patients should arrive fifteen minutes before their appointment "
            "to complete reception registration."
        ),
    },
    {
        "id": "D5",
        "language": "PT",
        "content": (
            "A equipe da clinica pode fornecer informacoes sobre "
            "os documentos necessarios para a consulta."
        ),
    },
    {
        "id": "D6",
        "language": "EN",
        "content": (
            "The clinic team can provide information about "
            "the documents required for an appointment."
        ),
    },
    {
        "id": "D7",
        "language": "PT",
        "content": (
            "O horario de funcionamento da clinica depende da unidade. "
            "Confirme o horario diretamente com a recepcao."
        ),
    },
    {
        "id": "D8",
        "language": "EN",
        "content": (
            "Clinic opening hours depend on the location. "
            "Confirm the schedule directly with reception."
        ),
    },
]

QUERIES = [
    {
        "id": "Q1",
        "language": "PT",
        "text": "Como posso marcar uma consulta?",
        "expected": "D1",
    },
    {
        "id": "Q2",
        "language": "EN",
        "text": "How can I book a medical appointment?",
        "expected": "D2",
    },
    {
        "id": "Q3",
        "language": "PT",
        "text": "Quanto tempo antes devo chegar?",
        "expected": "D3",
    },
    {
        "id": "Q4",
        "language": "EN",
        "text": "How early should I arrive before my appointment?",
        "expected": "D4",
    },
    {
        "id": "Q5",
        "language": "PT_EN",
        "text": "Which documents are needed for an appointment?",
        "expected": "D5",
    },
    {
        "id": "Q6",
        "language": "EN_PT",
        "text": "Quais documentos preciso levar para a consulta?",
        "expected": "D6",
    },
    {
        "id": "Q7",
        "language": "PT_EN",
        "text": "How can I confirm the clinic opening hours?",
        "expected": "D7",
    },
    {
        "id": "Q8",
        "language": "EN_PT",
        "text": "Como posso confirmar o horario de funcionamento?",
        "expected": "D8",
    },
]

TOP_K_VALUES = [3, 5, 8]
THRESHOLDS = [0.50, 0.60, 0.70, 0.75]


def cosine_similarity(vector_a, vector_b):
    if len(vector_a) != len(vector_b):
        raise ValueError("Embedding dimensions do not match.")

    dot_product = sum(a * b for a, b in zip(vector_a, vector_b, strict=True))

    norm_a = math.sqrt(sum(value * value for value in vector_a))
    norm_b = math.sqrt(sum(value * value for value in vector_b))

    if norm_a == 0 or norm_b == 0:
        raise ValueError("Cannot compare zero vectors.")

    return dot_product / (norm_a * norm_b)


async def main():
    provider = GeminiEmbeddingProvider()

    print("\nPART C - RETRIEVAL EXPERIMENT")
    print("Model:", settings.gemini_embedding_model)
    print("Dimensions:", settings.gemini_embedding_output_dimensionality)
    print("Documents:", len(DOCUMENTS))
    print("Queries:", len(QUERIES))
    print("\nGenerating document embeddings...")

    document_vectors = {}

    for document in DOCUMENTS:
        vector = await provider.embed_document(document["content"])

        if len(vector) != settings.gemini_embedding_output_dimensionality:
            raise ValueError("Invalid document embedding dimensions.")

        document_vectors[document["id"]] = vector

    print("Generating query embeddings...")

    query_vectors = {}

    for query in QUERIES:
        vector = await provider.embed_query(query["text"])

        if len(vector) != settings.gemini_embedding_output_dimensionality:
            raise ValueError("Invalid query embedding dimensions.")

        query_vectors[query["id"]] = vector

    rankings = {}

    for query in QUERIES:
        query_vector = query_vectors[query["id"]]

        scores = []

        for document in DOCUMENTS:
            score = cosine_similarity(
                query_vector,
                document_vectors[document["id"]],
            )

            scores.append((document["id"], score))

        rankings[query["id"]] = sorted(
            scores,
            key=lambda item: item[1],
            reverse=True,
        )

    print("\nTOP-1 RETRIEVAL RESULTS")
    print("-" * 65)
    print(f"{'QUERY':<12}{'EXPECTED':<12}{'ACTUAL':<12}{'SCORE':<12}{'RESULT'}")
    print("-" * 65)

    top1_correct = 0

    for query in QUERIES:
        best_id, best_score = rankings[query["id"]][0]
        passed = best_id == query["expected"]

        if passed:
            top1_correct += 1

        print(
            f"{query['id']:<12}"
            f"{query['expected']:<12}"
            f"{best_id:<12}"
            f"{best_score:<12.4f}"
            f"{'PASS' if passed else 'FAIL'}"
        )

    print("-" * 65)
    print(f"Top-1 accuracy: {top1_correct}/{len(QUERIES)}")

    print("\nTOP-K AND THRESHOLD COMPARISON")
    print("-" * 85)
    print(
        f"{'TOP-K':<10}"
        f"{'THRESHOLD':<12}"
        f"{'HITS':<10}"
        f"{'RETRIEVED':<12}"
        f"{'PRECISION':<12}"
        f"{'RECALL':<12}"
    )
    print("-" * 85)

    for top_k in TOP_K_VALUES:
        for threshold in THRESHOLDS:
            hits = 0
            retrieved_count = 0

            for query in QUERIES:
                ranked = rankings[query["id"]][:top_k]

                accepted = [item for item in ranked if item[1] >= threshold]

                retrieved_count += len(accepted)

                if any(
                    document_id == query["expected"] for document_id, score in accepted
                ):
                    hits += 1

            precision = hits / retrieved_count if retrieved_count else 0.0
            recall = hits / len(QUERIES)

            print(
                f"{top_k:<10}"
                f"{threshold:<12.2f}"
                f"{hits:<10}"
                f"{retrieved_count:<12}"
                f"{precision:<12.3f}"
                f"{recall:<12.3f}"
            )

    print("-" * 85)
    print("\nExperiment completed.")
    print("Synthetic data only. No database changes were made.")
    print("No existing knowledge documents or chunks were modified.")


if __name__ == "__main__":
    asyncio.run(main())
