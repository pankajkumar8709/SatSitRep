"""Prove the copilot_ro role is read-only and scoped to v_* views. Prints no secrets."""
from sqlalchemy import text

import app.envload  # noqa: F401
from app.db.session import copilot_engine

eng = copilot_engine()
with eng.connect() as c:
    print("copilot login as:", c.execute(text("select current_user")).scalar())
    c.execute(text("select set_config('app.event_id', '1', false)"))
    print("v_event_stats readable:", c.execute(text("select count(*) from v_event_stats")).scalar() is not None)
for label, sql in [("read base table events", "select count(*) from events"),
                   ("insert into query_log", "insert into query_log (sql, result) values ('x', '{}')"),
                   ("drop view", "drop view v_roads")]:
    try:
        with eng.begin() as c:
            c.execute(text(sql))
        print(f"{label}: ALLOWED (bad)")
    except Exception as e:
        print(f"{label}: denied ({type(getattr(e, 'orig', e)).__name__})")
