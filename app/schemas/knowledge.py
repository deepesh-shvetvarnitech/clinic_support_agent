from datetime import datetime
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    field_validator,
    model_validator,
)

KnowledgeSourceType = Literal[
    "pdf",
    "csv",
    "text",
    "markdown",
    "url",
]

KnowledgeStatus = Literal[
    "draft",
    "pending",
    "approved",
    "rejected",
    "archived",
]

KnowledgeChunkStatus = Literal[
    "pending",
    "approved",
    "rejected",
]


class WebsiteSourceCreate(BaseModel):
    """Create one website knowledge source."""

    title: str = Field(min_length=3, max_length=255)
    url: HttpUrl

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("Title cannot be empty.")

        return value

    @field_validator("url")
    @classmethod
    def validate_url_scheme(cls, value: HttpUrl) -> HttpUrl:
        if value.scheme not in {"http", "https"}:
            raise ValueError("Only HTTP and HTTPS URLs are allowed.")

        return value


class WebsiteSourceBulkCreate(BaseModel):
    """Create multiple website knowledge sources in one request."""

    sources: list[WebsiteSourceCreate] = Field(
        min_length=1,
        max_length=20,
    )

    @model_validator(mode="after")
    def validate_unique_urls(self):
        normalized_urls = [str(source.url).rstrip("/") for source in self.sources]

        if len(normalized_urls) != len(set(normalized_urls)):
            raise ValueError("Duplicate URLs are not allowed in one request.")

        return self


class KnowledgeDocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    source_type: KnowledgeSourceType
    source_uri: str | None
    status: KnowledgeStatus
    uploaded_by_user_id: int
    approved_by_user_id: int | None
    approved_at: datetime | None
    fetched_at: datetime | None
    created_at: datetime


class KnowledgeDocumentListResponse(BaseModel):
    items: list[KnowledgeDocumentResponse]
    total: int
    page: int
    page_size: int


class KnowledgeBulkCreateResponse(BaseModel):
    items: list[KnowledgeDocumentResponse]
    total: int
    message: str


class KnowledgeActionResponse(BaseModel):
    message: str
    document_id: int
    status: KnowledgeStatus


# ==========================================================
# KNOWLEDGE CHUNK INSPECTION
# ==========================================================


class KnowledgeChunkResponse(BaseModel):
    id: int
    document_id: int
    chunk_index: int
    content: str
    language: str
    status: KnowledgeChunkStatus
    embedding_model: str | None
    embedding_dimensions: int
    source_page: int | None
    character_count: int
    created_at: datetime


class KnowledgeChunkListResponse(BaseModel):
    document_id: int
    total: int
    page: int
    page_size: int
    items: list[KnowledgeChunkResponse]


class KnowledgeProcessingStatusResponse(BaseModel):
    document_id: int
    title: str
    document_status: KnowledgeStatus
    source_type: KnowledgeSourceType
    fetched_at: datetime | None
    extracted_character_count: int
    total_chunks: int
    pending_chunks: int
    approved_chunks: int
    rejected_chunks: int
    embedded_chunks: int
    embedding_model: str | None
    embedding_dimensions: int | None


# ==========================================================
# CHUNK PREVIEW
# ==========================================================


class KnowledgeChunkPreviewRequest(BaseModel):
    text: str = Field(min_length=1, max_length=50000)
    chunk_size: int = Field(default=600, ge=100, le=600)
    chunk_overlap: int = Field(default=150, ge=0, le=599)

    @model_validator(mode="after")
    def validate_overlap(self):
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("Chunk overlap must be smaller than chunk size.")

        return self


class KnowledgeChunkPreviewItem(BaseModel):
    chunk_index: int
    content: str
    language: str
    source_page: int | None
    character_count: int


class KnowledgeChunkPreviewResponse(BaseModel):
    total_chunks: int
    chunk_size: int
    chunk_overlap: int
    items: list[KnowledgeChunkPreviewItem]


# ==========================================================
# EMBEDDING PREVIEW
# ==========================================================


class KnowledgeEmbeddingPreviewRequest(BaseModel):
    text: str = Field(min_length=1, max_length=10000)


class KnowledgeEmbeddingPreviewResponse(BaseModel):
    embedding_model: str
    embedding_dimensions: int
    valid: bool


# ==========================================================
# RETRIEVAL TEST
# ==========================================================


class KnowledgeRetrievalTestRequest(BaseModel):
    query: str = Field(min_length=1, max_length=5000)
    language: str | None = Field(default=None, max_length=10)
    source_type: KnowledgeSourceType | None = None
    document_id: int | None = Field(default=None, ge=1)

    @field_validator("query")
    @classmethod
    def validate_query(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("Retrieval query cannot be empty.")

        return value


class KnowledgeRetrievedSourceResponse(BaseModel):
    document_id: int
    document_title: str
    source_type: str
    chunk_id: int
    chunk_index: int
    similarity: float
    source_page: int | None
    semantic_rank: int | None
    keyword_rank: int | None
    rrf_score: float


class KnowledgeRetrievalTestResponse(BaseModel):
    query: str
    total_sources: int
    context: str
    sources: list[KnowledgeRetrievedSourceResponse]
