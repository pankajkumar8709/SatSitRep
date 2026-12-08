"""Environment-driven settings. No secrets in code."""
from __future__ import annotations

import os
from dataclasses import dataclass, field

from app.envload import load as _load_dotenv

# Read the repo-root .env for every entry point (seed, pipeline, uvicorn, scripts). Real environment variables win,
# and on a host with no .env file (Hugging Face Space) this does nothing.
_load_dotenv()


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _copilot_url() -> str:
    """Use DATABASE_URL_COPILOT if it is a real URL. Otherwise build it from DATABASE_URL (same host and database)
    with the copilot_ro role and COPILOT_RO_PASSWORD, so only one password has to be kept."""
    explicit = _env("DATABASE_URL_COPILOT")
    if explicit and "YOUR_HOST" not in explicit:
        return explicit
    base, pw = _env("DATABASE_URL"), _env("COPILOT_RO_PASSWORD")
    if not base or not pw:
        return ""
    from urllib.parse import quote, urlsplit, urlunsplit

    u = urlsplit(base)
    host = u.hostname or ""
    netloc = "copilot_ro:" + quote(pw, safe="") + "@" + host + (f":{u.port}" if u.port else "")
    return urlunsplit((u.scheme, netloc, u.path, u.query, ""))


def _api_url() -> str:
    """DATABASE_URL_API if it names a different login from DATABASE_URL. Otherwise, when API_RO_PASSWORD is set, the same host and
    database with the least-privilege satsitrep_api role. Falls back to DATABASE_URL (local development only)."""
    explicit, base, pw = _env("DATABASE_URL_API"), _env("DATABASE_URL"), _env("API_RO_PASSWORD")
    if explicit and explicit != base:
        return explicit
    if base and pw:
        from urllib.parse import quote, urlsplit, urlunsplit

        u = urlsplit(base)
        return urlunsplit((u.scheme, "satsitrep_api:" + quote(pw, safe="") + "@" + (u.hostname or "") + (f":{u.port}" if u.port else ""), u.path, u.query, ""))
    return explicit or base


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default_factory=lambda: _env("DATABASE_URL"))
    database_url_api: str = field(default_factory=lambda: _api_url())
    database_url_copilot: str = field(default_factory=lambda: _copilot_url())
    groq_api_key: str = field(default_factory=lambda: _env("GROQ_API_KEY"))
    groq_base_url: str = field(default_factory=lambda: _env("GROQ_BASE_URL", "https://api.groq.com/openai/v1"))
    groq_model: str = field(default_factory=lambda: _env("GROQ_MODEL", "openai/gpt-oss-120b"))
    allowed_origins: list[str] = field(
        default_factory=lambda: [o.strip() for o in _env("ALLOWED_ORIGINS", "http://localhost:5173").split(",") if o.strip()]
    )
    access_code: str = field(default_factory=lambda: _env("ACCESS_CODE"))


def get_settings() -> Settings:
    return Settings()