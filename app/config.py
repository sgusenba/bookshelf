from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path("/etc/bookshelf/bookshelf.env")


def _env_files() -> tuple[str, ...]:
    """The system env file, plus ./.env for development if it can be read (the CLI may run from /root)."""
    files = [str(ENV_FILE)]
    try:
        if Path(".env").is_file():
            files.append(".env")
    except OSError:
        pass
    return tuple(files)


class Settings(BaseSettings):
    """Configuration from environment variables (prefix BOOKSHELF_) or the env file."""

    model_config = SettingsConfigDict(
        env_file=_env_files(),
        env_prefix="BOOKSHELF_",
        extra="ignore",
    )

    # Default: peer authentication over the local Unix socket (OS user "bookshelf").
    database_url: str = "postgresql+psycopg://bookshelf@/bookshelf?host=/var/run/postgresql"
    secret_key: str = "dev-insecure-change-me"
    data_dir: Path = Path("/var/lib/bookshelf")
    secure_cookies: bool = False

    # Metadata sources
    google_books_api_key: str | None = None
    http_timeout: float = 10.0
    user_agent: str = "bookshelf/0.1 (self-hosted book catalog)"

    # Image recognition
    tesseract_langs: str = "deu+eng"
    match_threshold: float = 0.85
    review_threshold: float = 0.5
    max_image_side: int = 2400

    # Gemini fallback (optional)
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-flash-latest"
    gemini_daily_budget: int = 20
    gemini_rpm: int = 5
    # Optional local vision model served by Ollama on this machine.
    local_ai_url: str = "http://127.0.0.1:11434"
    # Smallest model that answers directly (the plain qwen3-vl tags "think" first and run out of tokens).
    local_ai_model: str = "qwen3-vl:2b-instruct"
    local_ai_timeout: float = 900.0

    # Housekeeping
    scan_retention_days: int = 30

    @property
    def covers_dir(self) -> Path:
        return self.data_dir / "covers"

    @property
    def scans_dir(self) -> Path:
        return self.data_dir / "scans"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"


@lru_cache
def get_settings() -> Settings:
    return Settings()
