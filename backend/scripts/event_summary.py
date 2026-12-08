"""Summarise one event's pipeline output from Neon for a sanity check."""
import sys

from sqlalchemy import text

import app.config  # noqa: F401
from app.db.session import admin_engine

slug = sys.argv[1] if len(sys.argv) > 1 else "sikkim-2023-10"
with admin_engine().connect() as c:
    e = c.execute(text("SELECT id, ST_XMin(bbox), ST_YMin(bbox), ST_XMax(bbox), ST_YMax(bbox) FROM events WHERE slug=:s"), {"s": slug}).one()
    eid = e[0]
    c.execute(text("SELECT set_config('app.event_id', :e, false)"), {"e": str(eid)})
    print("bbox:", [round(float(x), 3) for x in e[1:]])
    s = c.execute(text("SELECT * FROM v_event_stats")).mappings().one()
    print("stats:", {k: (float(v) if v is not None else None) for k, v in s.items() if k != "event_id"})
    print("flood polygons (confidence, km2, centroid lon/lat, parts):")
    for r in c.execute(text("SELECT confidence, area_km2, ST_X(ST_Centroid(geom)), ST_Y(ST_Centroid(geom)), ST_NumGeometries(geom) "
                            "FROM flood_extent WHERE event_id=:e ORDER BY confidence"), {"e": eid}):
        print(f"   {r[0]:<7} {float(r[1]):.3f}  {r[2]:.3f},{r[3]:.3f}  {r[4]} parts")
    print("roads:", dict(c.execute(text("SELECT road_class, COUNT(*) FROM roads WHERE event_id=:e GROUP BY 1 ORDER BY 2 DESC LIMIT 6"), {"e": eid}).all()))
    print("bridges flooded:", c.execute(text("SELECT COUNT(DISTINCT osm_id) FROM roads WHERE event_id=:e AND is_bridge AND flooded"), {"e": eid}).scalar(),
          "of", c.execute(text("SELECT COUNT(DISTINCT osm_id) FROM roads WHERE event_id=:e AND is_bridge"), {"e": eid}).scalar())
    print("top bridges (rank, name, buildings isolated, settlements, status):")
    for r in c.execute(text("SELECT rank, COALESCE(name,'(unnamed)'), people_isolated, settlements_isolated, bridge_status FROM bridge_criticality "
                            "WHERE event_id=:e ORDER BY rank LIMIT 5"), {"e": eid}):
        print("  ", tuple(r))
    print("bridges isolating anyone:", c.execute(text("SELECT COUNT(*) FROM bridge_criticality WHERE event_id=:e AND people_isolated > 0"), {"e": eid}).scalar())
    print("settlements (name, buildings, status):")
    for r in c.execute(text("SELECT s.name, s.building_count, r.status FROM settlements s JOIN reachability r ON r.settlement_id=s.id "
                            "WHERE s.event_id=:e ORDER BY s.building_count DESC LIMIT 24"), {"e": eid}):
        print("  ", tuple(r))
