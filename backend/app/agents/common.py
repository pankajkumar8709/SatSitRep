from __future__ import annotations

import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Iterator

from sqlalchemy import text

from app.db.session import admin_engine

CACHE_ROOT = Path(__file__).resolve().parents[3] / "data" / "cache"


class StepError(RuntimeError):
    def __init__(self, code: str, message: str, retryable: bool = True) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable


@dataclass(frozen=True)
class EventRow:
    id: int
    slug: str
    name: str
    event_date: date
    bbox: tuple[float, float, float, float]
    routing_bbox: tuple[float, float, float, float]

    @property
    def cache(self) -> Path:
        return CACHE_ROOT / self.slug


def load_event(slug: str) -> EventRow:
    with admin_engine().connect() as c:
        r = c.execute(text(
            "SELECT id, slug, name, event_date, ST_XMin(bbox), ST_YMin(bbox), ST_XMax(bbox), ST_YMax(bbox), "
            "ST_XMin(routing_bbox), ST_YMin(routing_bbox), ST_XMax(routing_bbox), ST_YMax(routing_bbox) FROM events WHERE slug=:s"),
            {"s": slug}).first()
    if r is None:
        raise StepError("NOT_FOUND", f"event {slug} not found; run: python -m app.db.seed --init")
    return EventRow(r[0], r[1], r[2], r[3], tuple(float(x) for x in r[4:8]), tuple(float(x) for x in r[8:12]))  # type: ignore[arg-type]


def log(event_id: int, run_id: int | None, agent: str, step: str, status: str, message: str = "", duration_ms: int | None = None) -> None:
    with admin_engine().begin() as c:
        c.execute(text("INSERT INTO agent_events (event_id, run_id, agent, step, status, message, duration_ms) "
                       "VALUES (:e,:r,:a,:s,:st,:m,:d)"),
                  {"e": event_id, "r": run_id, "a": agent, "s": step, "st": status, "m": message[:500], "d": duration_ms})
    print(f"[{agent}:{step}] {status} {message}" + (f" ({duration_ms} ms)" if duration_ms is not None else ""))


@contextmanager
def timed() -> Iterator[dict[str, Any]]:
    box: dict[str, Any] = {}
    t0 = time.perf_counter()
    yield box
    box["ms"] = int((time.perf_counter() - t0) * 1000)


def next_ids(conn: Any, table: str, n: int) -> int:
    """Reserve n ids from the table sequence and return the first one."""
    return int(conn.execute(text(f"SELECT setval(pg_get_serial_sequence('{table}','id'), "
                                 f"nextval(pg_get_serial_sequence('{table}','id')) + :n - 1) - :n + 1"), {"n": n}).scalar())