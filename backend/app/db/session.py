"""Engines and helpers. The API engine and the copilot engine use different DB roles."""
from __future__ import annotations

from contextlib import contextmanager
from functools import lru_cache
from typing import Any, Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine

from app.config import get_settings

# pool_pre_ping costs a full round trip per checkout (~270 ms to Neon us-east-2 from India). Recycle connections
# before Neon's idle timeout instead, and let a stale connection fail fast once.
POOL = {"pool_pre_ping": False, "pool_recycle": 240, "pool_reset_on_return": None}


def _normalize(url: str) -> str:
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


@lru_cache
def api_engine() -> Engine:
    url = get_settings().database_url_api
    if not url:
        raise RuntimeError("DATABASE_URL_API (or DATABASE_URL) is not set")
    return create_engine(_normalize(url), pool_size=5, max_overflow=2, **POOL)


@lru_cache
def admin_engine() -> Engine:
    url = get_settings().database_url
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    return create_engine(_normalize(url), pool_pre_ping=True)


@lru_cache
def copilot_engine() -> Engine:
    url = get_settings().database_url_copilot
    if not url:
        raise RuntimeError("DATABASE_URL_COPILOT is not set")
    return create_engine(_normalize(url), pool_size=3, max_overflow=1, **POOL)


@contextmanager
def event_conn(event_id: int, engine: Engine | None = None) -> Iterator[Connection]:
    """Connection with app.event_id set, so v_* views are scoped to one event."""
    eng = engine or api_engine()
    with eng.begin() as conn:
        conn.execute(text("SELECT set_config('app.event_id', :e, true)"), {"e": str(int(event_id))})
        yield conn


def rows(conn: Connection, sql: str, **params: Any) -> list[dict[str, Any]]:
    return [dict(r._mapping) for r in conn.execute(text(sql), params)]