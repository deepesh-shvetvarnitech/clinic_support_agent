import asyncio
import logging
import math

from google import genai
from google.genai import types

from app.core.config import settings

logger = logging.getLogger(__name__)


class GeminiEmbeddingProvider:
    """Generate document and query embeddings using Gemini."""

    DOCUMENT_TASK = "RETRIEVAL_DOCUMENT"
    QUERY_TASK = "RETRIEVAL_QUERY"

    def __init__(self) -> None:
        if not settings.gemini_api_key:
            raise ValueError(
                "GEMINI_API_KEY is not configured in environment variables."
            )

        self.client = genai.Client(
            api_key=settings.gemini_api_key,
            http_options=types.HttpOptions(
                timeout=int(settings.llm_timeout_seconds * 1000)
            ),
        )

    async def embed_document(self, text: str) -> list[float]:
        """Generate an embedding for a knowledge document chunk."""
        return await self._embed(
            text=text,
            task_type=self.DOCUMENT_TASK,
        )

    async def embed_query(self, text: str) -> list[float]:
        """Generate an embedding for a customer retrieval query."""
        return await self._embed(
            text=text,
            task_type=self.QUERY_TASK,
        )

    async def _embed(
        self,
        text: str,
        task_type: str,
    ) -> list[float]:
        """Generate and validate an embedding vector."""

        if not isinstance(text, str) or not text.strip():
            raise ValueError("Embedding input must be a non-empty string.")

        retry_count = settings.embedding_max_retries

        for attempt in range(retry_count + 1):
            try:
                response = await self.client.aio.models.embed_content(
                    model=settings.gemini_embedding_model,
                    contents=text,
                    config=types.EmbedContentConfig(
                        task_type=task_type,
                        output_dimensionality=(
                            settings.gemini_embedding_output_dimensionality
                        ),
                    ),
                )

                if not response.embeddings:
                    raise RuntimeError("Gemini returned an empty embedding response.")

                values = response.embeddings[0].values

                if not values:
                    raise RuntimeError("Gemini returned an empty embedding vector.")

                vector = [float(value) for value in values]

                expected_dimensions = settings.gemini_embedding_output_dimensionality

                if len(vector) != expected_dimensions:
                    raise RuntimeError(
                        "Invalid embedding dimensions: "
                        f"expected {expected_dimensions}, "
                        f"received {len(vector)}."
                    )

                if not all(math.isfinite(value) for value in vector):
                    raise RuntimeError("Embedding contains invalid numeric values.")

                return vector

            except (ValueError, TypeError):
                raise

            except Exception as exc:
                if attempt >= retry_count:
                    logger.exception("Gemini embedding failed after all retries.")
                    raise RuntimeError(
                        "Gemini embedding request failed after all retries."
                    ) from exc

                delay = 2**attempt

                logger.warning(
                    "Gemini embedding attempt %s failed. Retrying in %s seconds.",
                    attempt + 1,
                    delay,
                )

                await asyncio.sleep(delay)

        raise RuntimeError("Gemini embedding request failed.")
