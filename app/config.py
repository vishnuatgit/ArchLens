from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_database_url(url: str) -> str:
    """
    Points PostgreSQL URLs at the psycopg 3 driver. Hosts such as Neon, Render and Heroku
    hand out `postgres://` or `postgresql://`, which SQLAlchemy would read as the older
    psycopg2 driver (or, for `postgres://`, reject). Other URLs are returned unchanged.
    """
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


class Settings(BaseSettings):
    """
    Application settings for ArchLens.
    Loads variables from environment or a local .env file.
    """

    DATABASE_URL: str = "sqlite:///./ArchLens.db"
    GITHUB_TOKEN: str | None = None
    LOG_LEVEL: str = "INFO"

    # Public demo protection: reuse recent reports instead of calling GitHub again,
    # and cap how many new analyses one client can start per window (0 disables each)
    ANALYSIS_CACHE_MINUTES: int = 60
    ANALYSIS_RATE_LIMIT: int = 5
    ANALYSIS_RATE_WINDOW_SECONDS: int = 600

    # How many reverse proxies sit in front of the app and append to X-Forwarded-For. The caller's
    # address is the Nth entry from the right; entries further left are client-controlled.
    # 1 suits Render (one hop); use 0 when the app is reachable directly (the header is ignored).
    TRUSTED_PROXIES: int = Field(default=1, ge=0, validation_alias="ARCHLENS_TRUSTED_PROXIES")

    # Load the bundled example reports on startup when the database is empty
    SEED_EXAMPLES: bool = True

    @field_validator("DATABASE_URL")
    @classmethod
    def _use_psycopg_for_postgres(cls, url: str) -> str:
        return normalize_database_url(url)

    # Configure Pydantic to read from .env file if it exists
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


# Instantiate settings to be imported across the application
settings = Settings()

# Project links shown in the footer, the About page and exported reports
SITE = {
    "author": "Vishnu Jayanth",
    "portfolio_url": "https://vishnuatgit.github.io",
    "repo_url": "https://github.com/vishnuatgit/ArchLens",
}
