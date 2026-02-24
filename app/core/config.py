from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "Lotty A/B Platform"
    VERSION: str = "0.1.0"
    API_V1_STR: str = "/api/v1"

    # Auth
    SECRET_KEY: str = "my_secret_key"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/lotty"

    # Redis
    REDIS_URL: str = "redis://redis:6379/0"
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0
    REDIS_PASSWORD: str | None = None

    # ClickHouse
    CLICKHOUSE_URL: str = "http://clickhouse:8123"

    # Auth
    ADMIN_EMAIL: str = "admin@admin.com"
    ADMIN_PASSWORD: str = "admin123456"

    # Logging
    LOG: bool = True
    LOG_LEVEL: str = "INFO"
    LOG_FILE_PATH: str = "./logs/app.log"

    # Notifications
    APP_ENV: str = "dev"
    NOTIFY_SLACK_WEBHOOKS_JSON: str = "{}"
    NOTIFY_TELEGRAM_BOT_TOKEN: str = ""
    NOTIFY_HTTP_TIMEOUT_SECONDS: int = 5
    NOTIFY_DELIVERY_MAX_RETRIES: int = 3

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", case_sensitive=True
    )


settings = Settings()
