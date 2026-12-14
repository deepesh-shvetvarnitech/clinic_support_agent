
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

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


# Centralized settings object
settings = Settings()
