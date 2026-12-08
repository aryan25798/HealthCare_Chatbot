"""Application configuration loaded from environment variables."""

from functools import lru_cache
import os
from pathlib import Path
from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")
load_dotenv(BACKEND_DIR.parent / ".env")


class Settings:
    """Typed runtime settings for online, offline, personal, and kiosk execution modes."""

    def __init__(self) -> None:
        self.app_env: str = os.getenv("APP_ENV", "development").strip().lower()
        default_db = f"sqlite:///{(BACKEND_DIR / 'data' / 'triage.db').as_posix()}"
        self.database_url: str = os.getenv("DATABASE_URL", default_db).strip()
        default_excel = str(BACKEND_DIR / "data" / "gp_doctors.xlsx")
        self.gp_excel_path: str = os.getenv("GP_EXCEL_PATH", default_excel).strip()

        raw_origins = os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173",
        )
        self.cors_origins: list[str] = [
            origin.strip() for origin in raw_origins.split(",") if origin.strip()
        ]

        self.ai_provider: str = os.getenv("AI_PROVIDER", "openai").strip().lower()
        self.openai_api_key: str = os.getenv("OPENAI_API_KEY", "").strip()
        self.openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
        self.gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
        self.gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
        self.llm_enabled: bool = (
            os.getenv("LLM_ENABLED", "true").strip().lower() in {"1", "true", "yes", "on"}
        )
        self.openai_timeout_seconds: float = float(
            os.getenv("OPENAI_TIMEOUT_SECONDS", "15")
        )

        # Security, Sessions & RBAC
        self.staff_api_token: str = os.getenv("STAFF_API_TOKEN", "").strip()
        self.mcp_auth_token: str = os.getenv("MCP_AUTH_TOKEN", "").strip()
        self.require_patient_session: bool = (
            os.getenv("REQUIRE_PATIENT_SESSION", "false").strip().lower()
            in {"1", "true", "yes", "on"}
        )
        self.personal_session_ttl_seconds: int = int(
            os.getenv("PERSONAL_SESSION_TTL_SECONDS", "3600")
        )
        self.kiosk_idle_timeout_seconds: int = int(
            os.getenv("KIOSK_IDLE_TIMEOUT_SECONDS", "180")
        )
        self.rate_limit_per_minute: int = int(
            os.getenv("RATE_LIMIT_PER_MINUTE", "60")
        )
        self.data_retention_days: int = int(
            os.getenv("DATA_RETENTION_DAYS", "90")
        )

        # Clinical Emergency Configuration
        self.emergency_number: str = os.getenv("EMERGENCY_NUMBER", "112").strip()
        self.ambulance_number: str = os.getenv("AMBULANCE_NUMBER", "108").strip()

    @property
    def is_openai_configured(self) -> bool:
        """Return True only when LLM is enabled and an OpenAI API key is provided."""
        return self.llm_enabled and bool(self.openai_api_key)

    @property
    def is_gemini_configured(self) -> bool:
        """Return True only when LLM is enabled and a Gemini API key is provided."""
        return self.llm_enabled and bool(self.gemini_api_key)

    @property
    def is_any_llm_configured(self) -> bool:
        """Return True when LLM is enabled and at least one AI provider key is configured."""
        return self.is_openai_configured or self.is_gemini_configured


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
