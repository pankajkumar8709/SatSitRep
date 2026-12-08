"""Orchestrator: deterministic state machine. Find scenes -> Download -> Map flood -> Impact -> Network -> Done.
Retries a failed step once. The LLM only writes the optional failure diagnosis; it never changes data or thresholds."""
from __future__ import annotations

import math
import re
import threading
import time
from datetime import date, datetime
from typing import Callable

from sqlalchemy import text

from app.agents import data_agent, mapping_agent, network_agent, optical_agent
from app.agents.common import EventRow, StepError, load_event, log, timed
from app.db.session import admin_engine
from app.i18n import t

STEPS: list[tuple[str, str, Callable[[EventRow], str]]] = [
    ("find_scenes", "data", data_agent.find_scenes),
    ("download", "data", data_agent.download),
    ("map_flood", "mapping", mapping_agent.map_flood),
    ("impact", "network", network_agent.load_and_intersect),
    ("network", "network", network_agent.network),
    ("validate", "optical", optical_agent.validate),
    ("debris", "optical", optical_agent.debris),
]
STEP_NAMES = [s[0] for s in STEPS]
# Optional steps never fail a run: an error is logged as a skip, because the headline results do not depend on them.
OPTIONAL_STEPS = {"validate", "debris"}


def diagnose(step: str, err: Exception) -> str:
    """Plain-language cause in at most 3 sentences. Falls back to the fixed i18n message."""
    code = getattr(err, "code", "")
    fixed = t("en", f"error.{code}") if code else str(err)[:200]
    try:
        from app.copilot import llm
        if not llm.providers():
            return fixed
        msg, _ = llm.chat([
            {"role": "system", "content": "You explain a failed satellite flood-mapping pipeline step to a control-room officer. "
             "Reply in at most 3 plain sentences. Do not suggest changing thresholds. Do not invent numbers."},
            {"role": "user", "content": f"Step: {step}. Error code: {code}. Message: {str(err)[:300]}"}])
        # gpt-oss emits narrow no-break spaces; Windows consoles drop them and words run together
        return re.sub(r"[\u00a0\u2000-\u200b\u202f\u205f\u3000]", " ", (msg.content or fixed)).strip()
    except Exception:
        return fixed


def _set_status(event_id: int, run_id: int, status: str, finished: bool = False) -> None:
    with admin_engine().begin() as c:
        c.execute(text("UPDATE runs SET status=:s, finished_at = CASE WHEN :f THEN now() ELSE finished_at END WHERE id=:r"),
                  {"s": status, "f": finished, "r": run_id})
        c.execute(text("UPDATE events SET status=:s WHERE id=:e"),
                  {"s": {"done": "ready", "failed": "failed", "running": "running"}.get(status, status), "e": event_id})


def run(slug: str, from_step: str | None = None, run_id: int | None = None) -> int:
    ev = load_event(slug)
    if run_id is None:
        with admin_engine().begin() as c:
            run_id = int(c.execute(text("INSERT INTO runs (event_id, status) VALUES (:e,'running') RETURNING id"), {"e": ev.id}).scalar_one())
    else:
        _set_status(ev.id, run_id, "running")
    _set_status(ev.id, run_id, "running")
    start_at = STEP_NAMES.index(from_step) if from_step else 0
    log(ev.id, run_id, "orchestrator", "start", "ok", f"event {slug}" + (f", from step {from_step}" if from_step else ""))
    for name, agent, fn in STEPS[start_at:]:
        for attempt in (1, 2):
            log(ev.id, run_id, agent, name, "started", "" if attempt == 1 else "retry")
            try:
                with timed() as tm:
                    msg = fn(ev)
                log(ev.id, run_id, agent, name, "ok", msg, tm["ms"])
                break
            except Exception as e:  # noqa: BLE001 - every failure is logged and shown to the user
                code = getattr(e, "code", "STEP_FAILED")
                if attempt == 1 and getattr(e, "retryable", True):
                    log(ev.id, run_id, agent, name, "retry", f"{code}: {str(e)[:200]}")
                    time.sleep(2)
                    continue
                if name in OPTIONAL_STEPS:
                    log(ev.id, run_id, agent, name, "ok", f"skipped: {code}: {str(e)[:200]}")
                    break
                log(ev.id, run_id, agent, name, "failed", f"{code}: {diagnose(name, e)}")
                _set_status(ev.id, run_id, "failed", True)
                raise
    with admin_engine().begin() as c:  # cached copilot answers were computed from the previous results
        c.execute(text("DELETE FROM answer_cache WHERE event_id=:e"), {"e": ev.id})
    log(ev.id, run_id, "orchestrator", "done", "ok", "pipeline complete")
    _set_status(ev.id, run_id, "done", True)
    return run_id


def create_event_and_run(name: str, event_date: str, bbox: list[float]) -> tuple[int, int]:
    """Live run (P1, local only): create an event row and start the pipeline in a background thread."""
    d = date.fromisoformat(event_date)
    minx, miny, maxx, maxy = bbox
    if not (maxx > minx and maxy > miny) or (maxx - minx) > 0.6 or (maxy - miny) > 0.6:
        raise StepError("BAD_BBOX", "bbox must be valid and at most 0.6 degrees on a side")
    slug = f"live-{datetime.utcnow():%Y%m%d%H%M%S}"
    with admin_engine().begin() as c:
        ev_id = int(c.execute(text(
            "INSERT INTO events (slug, name, region, event_date, bbox, routing_bbox, status) VALUES (:s,:n,'Custom',:d,"
            "ST_MakeEnvelope(:a,:b,:c,:e,4326), ST_Expand(ST_MakeEnvelope(:a,:b,:c,:e,4326), :ex, :ey), 'running') RETURNING id"),
            {"s": slug, "n": name[:120], "d": d, "a": minx, "b": miny, "c": maxx, "e": maxy,
             "ex": 0.135 / math.cos(math.radians((miny + maxy) / 2)), "ey": 0.135}).scalar_one())
        run_id = int(c.execute(text("INSERT INTO runs (event_id, status) VALUES (:e,'queued') RETURNING id"), {"e": ev_id}).scalar_one())
    threading.Thread(target=_safe_run, args=(slug, None, run_id), daemon=True).start()
    return run_id, ev_id


def _safe_run(slug: str, from_step: str | None, run_id: int) -> None:
    try:
        run(slug, from_step, run_id)
    except Exception:  # already logged to agent_events
        pass


def retry_run(run_id: int) -> None:
    with admin_engine().connect() as c:
        row = c.execute(text("SELECT e.slug, (SELECT step FROM agent_events a WHERE a.run_id=r.id AND a.status='failed' ORDER BY a.id DESC LIMIT 1) "
                             "FROM runs r JOIN events e ON e.id = r.event_id WHERE r.id=:r"), {"r": run_id}).first()
    if row and row[1] in STEP_NAMES:
        _safe_run(row[0], row[1], run_id)