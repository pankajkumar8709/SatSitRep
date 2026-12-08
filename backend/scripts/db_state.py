from sqlalchemy import text

import app.envload  # noqa: F401
from app.db.session import admin_engine

with admin_engine().connect() as c:
    print("events:", [r[0] for r in c.execute(text("SELECT slug FROM events ORDER BY id"))])
    print("fixture rows left:", c.execute(text("SELECT COUNT(*) FROM events WHERE slug LIKE 'e2e%'")).scalar())
    print("data rows (should be 0 before pipeline):", {t: c.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar()
          for t in ("flood_extent", "roads", "buildings", "settlements", "bridge_criticality")})
    print("query_log rows (audit trail kept):", c.execute(text("SELECT COUNT(*) FROM query_log")).scalar())
