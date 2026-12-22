import asyncio

from app.core.config import settings
from app.providers.gemini_embedding_provider import GeminiEmbeddingProvider
from scripts.part_c_retrieval_experiment import (
    DOCUMENTS,
    QUERIES,
    THRESHOLDS,
    TOP_K_VALUES,
    cosine_similarity,
)

RELEVANT_DOCUMENTS = {
    "Q1": {"D1", "D2"},
    "Q2": {"D1", "D2"},
    "Q3": {"D3", "D4"},
    "Q4": {"D3", "D4"},
    "Q5": {"D5", "D6"},
    "Q6": {"D5", "D6"},
    "Q7": {"D7", "D8"},
    "Q8": {"D7", "D8"},
}


async def main():
    provider = GeminiEmbeddingProvider()

    print("\nPART C - SEMANTIC RETRIEVAL EVALUATION")
    print("Model:", settings.gemini_embedding_model)
    print("Dimensions:", settings.gemini_embedding_output_dimensionality)
    print("Documents:", len(DOCUMENTS))
    print("Queries:", len(QUERIES))

    document_vectors = {}

    print("\nGenerating document embeddings...")

    for document in DOCUMENTS:
        document_vectors[document["id"]] = await provider.embed_document(
            document["content"]
        )

    query_vectors = {}

    print("Generating query embeddings...")

    for query in QUERIES:
        query_vectors[query["id"]] = await provider.embed_query(query["text"])

    rankings = {}

    for query in QUERIES:
        scores = []

        for document in DOCUMENTS:
            score = cosine_similarity(
                query_vectors[query["id"]],
                document_vectors[document["id"]],
            )
            scores.append((document["id"], score))

        rankings[query["id"]] = sorted(
            scores,
            key=lambda item: item[1],
            reverse=True,
        )

    print("\nTOP-1 SEMANTIC ACCURACY")
    print("-" * 65)
    print(f"{'QUERY':<12}{'TOP-1 DOC':<15}{'SCORE':<12}{'RELEVANT?'}")
    print("-" * 65)

    top1_correct = 0

    for query in QUERIES:
        query_id = query["id"]
        best_id, best_score = rankings[query_id][0]
        relevant = best_id in RELEVANT_DOCUMENTS[query_id]

        if relevant:
            top1_correct += 1

        print(
            f"{query_id:<12}{best_id:<15}"
            f"{best_score:<12.4f}"
            f"{'PASS' if relevant else 'FAIL'}"
        )

    print("-" * 65)
    print(f"Semantic Top-1 accuracy: {top1_correct}/{len(QUERIES)}")

    total_relevant = sum(len(RELEVANT_DOCUMENTS[query["id"]]) for query in QUERIES)

    print("\nSEMANTIC TOP-K AND THRESHOLD COMPARISON")
    print("-" * 95)
    print(
        f"{'TOP-K':<10}{'THRESHOLD':<12}"
        f"{'TRUE POS':<12}{'RETRIEVED':<12}"
        f"{'PRECISION':<12}{'RECALL':<12}{'F1':<12}"
    )
    print("-" * 95)

    results = []

    for top_k in TOP_K_VALUES:
        for threshold in THRESHOLDS:
            true_positives = 0
            retrieved_count = 0

            for query in QUERIES:
                query_id = query["id"]
                accepted = [
                    (document_id, score)
                    for document_id, score in rankings[query_id][:top_k]
                    if score >= threshold
                ]

                retrieved_count += len(accepted)

                true_positives += sum(
                    document_id in RELEVANT_DOCUMENTS[query_id]
                    for document_id, _ in accepted
                )

            precision = true_positives / retrieved_count if retrieved_count else 0.0
            recall = true_positives / total_relevant if total_relevant else 0.0
            f1 = (
                2 * precision * recall / (precision + recall)
                if precision + recall
                else 0.0
            )

            results.append(
                {
                    "top_k": top_k,
                    "threshold": threshold,
                    "precision": precision,
                    "recall": recall,
                    "f1": f1,
                    "retrieved": retrieved_count,
                }
            )

            print(
                f"{top_k:<10}{threshold:<12.2f}"
                f"{true_positives:<12}{retrieved_count:<12}"
                f"{precision:<12.3f}{recall:<12.3f}{f1:<12.3f}"
            )

    print("-" * 95)

    best = max(
        results,
        key=lambda item: (
            item["f1"],
            item["precision"],
            item["recall"],
        ),
    )

    print("\nBEST SYNTHETIC CONFIGURATION")
    print("Top-K:", best["top_k"])
    print("Threshold:", best["threshold"])
    print("Precision:", round(best["precision"], 3))
    print("Recall:", round(best["recall"], 3))
    print("F1:", round(best["f1"], 3))

    print("\nEvaluation completed.")
    print("Synthetic data only. No database changes were made.")
    print("No existing knowledge documents or chunks were modified.")


if __name__ == "__main__":
    asyncio.run(main())
