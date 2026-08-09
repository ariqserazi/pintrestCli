from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    reddit_client_id: str = ""
    reddit_client_secret: str = ""
    reddit_username: str = ""
    reddit_password: str = ""
    reddit_user_agent: str = "drama-clip-scout/0.1 by YOUR_REDDIT_USERNAME"
    x_bearer_token: str = ""
    x_target_accounts: str = ""
    database_url: str = f"sqlite:///{PROJECT_ROOT / 'data' / 'clips.db'}"
    download_root: str = str(PROJECT_ROOT / "data" / "downloads")
    default_subreddit: str = "LivestreamFail"
    api_host: str = "0.0.0.0"
    api_port: int = 8787
    hermes_gateway_internal_url: str = "http://hermes:8642"
    known_streamer_names: str = ""
    kiwifarms_bridge_url: str = ""
    kiwifarms_bridge_timeout_seconds: float = 75.0
    kiwifarms_base_url: str = "https://kiwifarms.st"
    kiwifarms_fallback_base_urls: str = ""
    kiwifarms_request_delay_seconds: float = 1.5
    kiwifarms_max_pages: int = 10
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3-64k"
    ollama_analysis_enabled: bool = True
    ollama_timeout_seconds: float = 120.0
    ollama_max_candidates: int = 10

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def x_accounts(self) -> List[str]:
        return [item.strip().lstrip("@") for item in self.x_target_accounts.split(",") if item.strip()]

    @property
    def streamers(self) -> List[str]:
        return [item.strip().lower() for item in self.known_streamer_names.split(",") if item.strip()]

    @property
    def kiwifarms_base_urls(self) -> List[str]:
        values = [self.kiwifarms_base_url, *self.kiwifarms_fallback_base_urls.split(",")]
        return list(dict.fromkeys(value.strip().rstrip("/") for value in values if value.strip()))

    @property
    def kiwifarms_bridge_configured(self) -> bool:
        return bool(self.kiwifarms_bridge_url.strip())

    @property
    def reddit_configured(self) -> bool:
        return all(
            [
                self.reddit_client_id,
                self.reddit_client_secret,
                self.reddit_username,
                self.reddit_password,
                self.reddit_user_agent,
            ]
        )

    @property
    def x_configured(self) -> bool:
        return bool(self.x_bearer_token)

    @property
    def download_root_path(self) -> Path:
        return Path(self.download_root).expanduser().resolve()

    @property
    def ollama_api_base(self) -> str:
        return self.ollama_base_url.rstrip("/")


@lru_cache
def get_settings() -> Settings:
    return Settings()
