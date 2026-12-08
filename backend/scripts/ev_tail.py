import sys

from sqlalchemy import text

from app.db.session import admin_engine

slug = sys.argv[1] if len(sys.argv) > 1 else None
with admin_engine().connect() as c:
    q = "select e.slug,a.step,a.status,left(a.message,260) from agent_events a join events e on e.id=a.event_id " + ("where e.slug=:s " if slug else "") + "order by a.id desc limit 5"
    for r in c.execute(text(q), {"s": slug} if slug else {}):
        print(r)
