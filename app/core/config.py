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
    access_token_expire_minutes: int = 30

    # Language settings
    default_language: str = "pt-BR"
    supported_languages: str = "pt-BR,en"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


# Centralized settings object
settings = Settings()
