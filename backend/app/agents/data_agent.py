"""Data Agent: scene pair, downloads, DEM terrain, OSM snapshot. Everything cached under data/cache/<slug>/."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import text

from app.agents.common import EventRow, StepError
from app.db.session import admin_engine
from app.pipeline import dem, osm
from app.pipeline.download import DownloadError, download_s1
from app.pipeline.grid import make_grid
from app.pipeline.scenes import NoPairError, find_scene_pair


def find_scenes(ev: EventRow) -> str:
    try:
        pair = find_scene_pair(ev.bbox, datetime(ev.event_date.year, ev.event_date.month, ev.event_date.day, tzinfo=timezone.utc))
    except NoPairError as e:
        raise StepError("NO_SAME_ORBIT_PAIR", str(e)) from e
    with admin_engine().begin() as c:
        c.execute(text("DELETE FROM scenes WHERE event_id=:e"), {"e": ev.id})
        for role, p in (("pre", pair.pre), ("post", pair.post)):
            c.execute(text("INSERT INTO scenes (event_id, sensor, role, acquired_at, relative_orbit, direction, product_id, selection_reason) "
                           "VALUES (:e,'S1',:r,:t,:o,:d,:p,:why)"),
                      {"e": ev.id, "r": role, "t": p.when, "o": p.orbit, "d": p.direction, "p": ",".join(p.products), "why": pair.reason})
    return f"orbit {pair.post.orbit} {pair.post.direction}, pre {pair.pre.when:%Y-%m-%d}, post {pair.post.when:%Y-%m-%d}, k={pair.k}"


def download(ev: EventRow) -> str:
    grid = make_grid(ev.bbox)
    with admin_engine().connect() as c:
        rows = c.execute(text("SELECT role, acquired_at, direction FROM scenes WHERE event_id=:e AND sensor='S1'"), {"e": ev.id}).all()
    if len(rows) != 2:
        raise StepError("NO_SAME_ORBIT_PAIR", "run find_scenes first")
    try:
        for role, when, direction in rows:
            download_s1(grid, when, direction, ev.cache / f"s1_{role}.tif")
        dem.terrain(grid, ev.cache / "terrain.npz")
        osm.fetch_all(ev.slug, ev.bbox, ev.routing_bbox, ev.event_date, ev.cache)
    except (DownloadError, osm.OsmError) as e:
        raise StepError("DOWNLOAD_FAILED", str(e), retryable=e.retryable) from e
    return f"grid {grid.width}x{grid.height}, cached in {ev.cache}"