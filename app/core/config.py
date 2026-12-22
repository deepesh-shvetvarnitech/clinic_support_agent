from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Application settings
    app_name: str = "AI-Powered Multilingual Clinic Support Platform"
    app_version: str = "1.0.0"
    debug: bool = True
    environment: str = "development"

    # Database settings
    database_url: str

    # Redis settings
    redis_url: str = "redis://localhost:6379/0"

    # Authentication settings
    secret_key: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7

    # Email verification settings
    verification_token_expire_minutes: int = 30

    # Password reset settings
    password_reset_token_expire_minutes: int = 15

    # SMTP email settings
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from_email: str | None = None
    smtp_use_tls: bool = True

    # Language settings
    default_language: str = "pt-BR"
    supported_languages: str = "pt-BR,en"

    # LLM provider settings
    llm_provider: str = "gemini"
    llm_model: str = "gemini-3.5-flash-lite"
    gemini_api_key: str | None = None

    # LLM request settings
    llm_timeout_seconds: float = 30.0
    llm_max_retries: int = 2
    llm_temperature: float = 0.2
    llm_max_tokens: int = 1000

    # Knowledge embedding settings
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_embedding_output_dimensionality: int = 768
    embedding_max_retries: int = 2

    # Knowledge chunking settings
    knowledge_chunk_size: int = 600
    knowledge_chunk_overlap: int = 150

    # Knowledge extraction settings
    knowledge_max_file_size_mb: int = 10
    knowledge_max_website_size_mb: int = 5
    knowledge_max_extracted_characters: int = 200000

    # RAG retrieval settings
    rag_top_k: int = 5
    rag_similarity_threshold: float = 0.60

    # Pinecone settings
    pinecone_api_key: SecretStr | None = None
    pinecone_index_name: str = "clinic-support-knowledge"
    pinecone_namespace: str = "clinic-support"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


settings = Settings()
