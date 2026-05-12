from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")

    service_token: str = "change-me-to-random-string"
    storage_dir: str = "/data/storage_state"
    headless: bool = True
    default_timeout_ms: int = 20000
    nav_wait_until: str = "domcontentloaded"  # load | domcontentloaded | networkidle
    max_text_chars: int = 12000
    user_agent: str = (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )

    # Phase 4.5 — browse() agent settings (gateway OpenAI-compat: OpenRouter / 9router / Together…)
    llm_api_key: str = Field(
        default="",
        validation_alias=AliasChoices(
            "LLM_API_KEY", "9ROUTER_API_KEY", "OPENROUTER_API_KEY"
        ),
    )
    llm_base_url: str = Field(
        default="https://api.9router.io/v1",
        validation_alias=AliasChoices("LLM_BASE_URL", "OPENROUTER_BASE_URL"),
    )
    browse_llm_model: str = "google/gemini-2.0-flash-001"
    browse_max_steps: int = 15
    browse_use_vision: bool = False
    browse_timeout_sec: int = 300


settings = Settings()
