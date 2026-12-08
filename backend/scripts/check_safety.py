"""Safety after the latency change: read-only still enforced, event scope not leaking across pooled connections."""
import time

from sqlalchemy import text

import app.envload  # noqa: F401
from app.copilot.executor import execute_guarded
from app.db.session import copilot_engine
from scripts.e2e_api import setup, teardown

eid = setup()
try:
    r = execute_guarded(eid, "SELECT affected_buildings FROM v_event_stats", "safety")
    print("scoped query sees fixture:", r.rows == [[1]])
    with copilot_engine().connect() as c:  # same pool, next checkout: app.event_id must be gone
        v = c.execute(text("select current_setting('app.event_id', true)")).scalar()
        ro = c.execute(text("show transaction_read_only")).scalar()
        print("no leaked event_id on next checkout:", v in (None, ""), "| read_only reset to:", ro)
    with copilot_engine().begin() as c:
        c.execute(text("SELECT set_config('transaction_read_only','on',true)"))
        try:
            c.execute(text("CREATE TEMP TABLE t(x int)"))
            print("write inside read-only txn: ALLOWED (bad)")
        except Exception as e:
            print("write inside read-only txn: denied", type(getattr(e, "orig", e)).__name__)
    ts = []
    for _ in range(3):
        t = time.perf_counter(); execute_guarded(eid, "SELECT flooded_km2 FROM v_event_stats", "timing"); ts.append(time.perf_counter() - t)
    print("guarded query+log after change (s):", [round(x, 2) for x in ts])
finally:
    teardown()
