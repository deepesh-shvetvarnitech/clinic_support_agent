from pydantic import BaseModel, ConfigDict, Field


class AISource(BaseModel):
    """Knowledge source used to generate an AI response."""

    model_config = ConfigDict(from_attributes=True)

    document_id: int
    document_title: str
    source_type: str
    chunk_id: int
    chunk_index: int
    similarity: float
    source_page: int | None = None
    semantic_rank: int | None = None
    keyword_rank: int | None = None
    rrf_score: float = 0.0


class AIResponse(BaseModel):
    """Validated response returned by the AI service."""

    model_config = ConfigDict(str_strip_whitespace=True)

    content: str = Field(min_length=1, max_length=10000)
    provider: str = Field(min_length=1, max_length=50)
    model: str = Field(min_length=1, max_length=100)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    sources: list[AISource] = Field(default_factory=list)
