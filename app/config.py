from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")

    # Đọc theo thứ tự: LLM_API_KEY > 9ROUTER_API_KEY > OPENROUTER_API_KEY (legacy)
    # Cho phép swap gateway mà không phải đổi tên env var ở docker-compose
    llm_api_key: str = Field(
        default="",
        validation_alias=AliasChoices(
            "LLM_API_KEY", "9ROUTER_API_KEY", "OPENROUTER_API_KEY"
        ),
    )
    llm_model: str = "google/gemini-2.0-flash-001"
    llm_base_url: str = "https://api.9router.io/v1"
    llm_temperature: float = 0.3
    llm_max_steps: int = 8

    telegram_bot_token: str
    telegram_mode: str = "polling"
    telegram_webhook_url: str = ""
    telegram_webhook_secret: str = ""
    telegram_allowed_users: str = ""
    telegram_owner_chat_id: str = ""

    database_url: str = "postgresql+asyncpg://app:app@db:5432/assistant"

    app_host: str = "0.0.0.0"
    app_port: int = 8000
    app_tz: str = "Asia/Ho_Chi_Minh"
    log_level: str = "INFO"

    digest_cron_hour: int = 8
    digest_cron_minute: int = 0
    reminder_poll_minutes: int = 1

    embedding_provider: str = "local"
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    embedding_dim: int = 384
    openai_api_key: str = ""
    memory_recall_limit: int = 3
    memory_recent_limit: int = 2
    memory_enabled: bool = True

    browser_service_url: str = "http://browser_service:8001"
    browser_service_token: str = "change-me-to-random-string"

    ack_delay_sec: int = 12

    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8000/api/google/callback"

    @property
    def allowed_user_ids(self) -> set[int]:
        raw = self.telegram_allowed_users.strip()
        if not raw:
            return set()
        return {int(x.strip()) for x in raw.split(",") if x.strip()}

    @property
    def owner_chat_id(self) -> int | None:
        if self.telegram_owner_chat_id.strip():
            return int(self.telegram_owner_chat_id.strip())
        allowed = self.allowed_user_ids
        return next(iter(allowed)) if len(allowed) == 1 else None


settings = Settings()
