from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # App
    app_name: str = "IMS"
    app_env: str = "development"
    secret_key: str = "change-me"

    # PostgreSQL
    database_url: str = "postgresql+asyncpg://ims_user:ims_pass@postgres:5432/ims"

    # MongoDB
    mongo_url: str = "mongodb://mongo:27017"
    mongo_db: str = "ims_signals"

    # Redis
    redis_url: str = "redis://redis:6379/0"

    # Anthropic
    anthropic_api_key: str = ""

    # Ingestion
    signal_queue_maxsize: int = 50000
    debounce_window_seconds: int = 10
    debounce_threshold: int = 100
    rate_limit_per_second: int = 5000

    # Metrics
    metrics_interval_seconds: int = 5

    class Config:
        env_file = ".env"
        extra = "ignore"


@lru_cache()
def get_settings() -> Settings:
    return Settings()
