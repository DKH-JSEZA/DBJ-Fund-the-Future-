"""Runtime settings, read from environment variables (12-factor).

Everything that varies between DBJ environments (dev / staging / production) lives here.
Business rules (programmes, eligibility, scoring weights) do NOT live here: they are
data files under config/countries/<code>/ so that DBJ staff can change them without code.
"""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    app_base_url: str = "http://localhost:8000"
    country_code: str = "jm"
    timezone: str = "America/Jamaica"
    database_url: str = f"sqlite:///{BASE_DIR / 'dev.db'}"

    secret_key: str = "dev-only-secret-change-me"
    data_encryption_key: str = ""

    anthropic_api_key: str = ""
    assistant_model: str = "claude-opus-5-5"

    kyc_provider: str = "mock"
    nids_provider: str = "mock"
    upload_dir: str = "data/uploads"
    # Google Maps JavaScript API key for pinning a business location. Restrict it to your domain
    # (HTTP referrer) in Google Cloud. Without a key the Fit form uses a built-in Jamaica map instead.
    google_maps_api_key: str = ""
    whatsapp_number: str = ""
    # WhatsApp Business Cloud API (Meta). With these set, the FAQ assistant also answers on WhatsApp.
    whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_verify_token: str = ""
    whatsapp_app_secret: str = ""  # Fund Finder WhatsApp line, international digits e.g. 1876XXXXXXX
    fx_provider: str = "boj"  # boj (live, with snapshot fallback) | snapshot
    fx_source_url: str = "https://boj.org.jm/market/foreign-exchange/counter-rates/"
    fx_cache_hours: float = 6
    upload_max_bytes: int = 3_000_000
    credit_bureau_provider: str = "mock"
    core_banking_provider: str = "mock"
    payments_provider: str = "mock"

    auto_approve_limit_jmd: int = 5_000_000
    session_hours: int = 8
    login_max_attempts: int = 5
    login_lockout_minutes: int = 15

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def rules_dir(self) -> Path:
        return BASE_DIR / "config" / "countries" / self.country_code

    def validate_for_production(self) -> None:
        problems = []
        if self.secret_key in ("", "change-me", "dev-only-secret-change-me") or len(self.secret_key) < 32:
            problems.append("SECRET_KEY must be a random value of 32+ characters")
        if not self.data_encryption_key:
            problems.append("DATA_ENCRYPTION_KEY must be set (Fernet key)")
        if self.database_url.startswith("sqlite"):
            problems.append("Use PostgreSQL in production, not SQLite")
        if not self.app_base_url.startswith("https://"):
            problems.append("APP_BASE_URL must be https in production")
        if problems:
            raise RuntimeError("Unsafe production configuration: " + "; ".join(problems))


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if s.is_production:
        s.validate_for_production()
    return s
