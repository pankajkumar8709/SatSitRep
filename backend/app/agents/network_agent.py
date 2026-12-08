"""Network Agent: load OSM features, intersect with flood, build graph, reachability, Bridge Criticality Index."""
from __future__ import annotations

import json
from typing import Any

from shapely.geometry import MultiLineString, shape
from sqlalchemy import text

from app.agents.common import EventRow, StepError, next_ids
from app.db.session import admin_engine
from app.pipeline.config import CFG
from app.pipeline.network import (
    SNAP,
    Piece,
    Way,
    bridge_index,
    build_graph,
    count_within,
    nearest_nodes,
    node_id,
    reachability,
    snap,
    split_ways,
)
from app.pipeline.osm import is_human_health_facility

BRIDGE_VALUES = {"yes", "viaduct", "aqueduct", "boardwalk", "cantilever", "covered", "movable", "trestle", "suspension"}
BUFFER_DEG = 0.00009  # about 10 m; used with the geometry index
BATCH = 4000


def _tags(f: dict[str, Any]) -> dict[str, Any]:
    return f["properties"]


def _osm_id(f: dict[str, Any]) -> int:
    return int(str(f["properties"].get("@osmId", "0")).split("/")[-1] or 0)


def _batches(rows: list[dict[str, Any]]):
    for i in range(0, len(rows), BATCH):
        yield rows[i:i + BATCH]


def _load_json(path) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))["features"]


def _ways(feats: list[dict[str, Any]]) -> list[Way]:
    ways: list[Way] = []
    for f in feats:
        g, t = f["geometry"], _tags(f)
        parts = [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"] if g["type"] == "MultiLineString" else []
        for part in parts:
            br = str(t.get("bridge", "no")).lower() in BRIDGE_VALUES
            ways.append(Way(_osm_id(f), [snap(x, y) for x, y, *_ in part], str(t.get("highway", "")), t.get("name"),
                            str(t.get("oneway", "no")).lower() in ("yes", "true", "1"), br))
    return ways


def load_and_intersect(ev: EventRow) -> str:
    roads_f, bld_f = _load_json(ev.cache / "osm_roads.json"), _load_json(ev.cache / "osm_buildings.json")
    hosp_f, set_f = _load_json(ev.cache / "osm_hospitals.json"), _load_json(ev.cache / "osm_settlements.json")
    pieces = split_ways(_ways(roads_f))
    if not pieces:
        raise StepError("NO_ROAD_DATA", "no road pieces after noding")
    hosp_pts: list[dict[str, Any]] = []
    for f in hosp_f:
        if not is_human_health_facility(_tags(f)):
            continue
        geom = shape(f["geometry"])
        if geom.is_empty:
            continue
        c = geom if geom.geom_type == "Point" else geom.centroid
        hosp_pts.append({"osm": _osm_id(f), "name": _tags(f).get("name") or "Unnamed facility",
                         "ft": _tags(f).get("amenity") or _tags(f).get("healthcare"), "wkt": c.wkt})
    if not hosp_pts:
        raise StepError("NO_HOSPITAL_IN_AREA", "no hospital or clinic in OpenStreetMap")
    bld_pts, bld_rows = [], []
    for f in bld_f:
        geom = shape(f["geometry"])
        polys = [geom] if geom.geom_type == "Polygon" else list(geom.geoms) if geom.geom_type == "MultiPolygon" else []
        for pg in polys:
            bld_rows.append({"osm": _osm_id(f), "wkt": pg.wkt})
            c = pg.centroid
            bld_pts.append((c.x, c.y))
    sets = [{"osm": _osm_id(f), "name": _tags(f).get("name") or None, "hi": _tags(f).get("name:hi"),
             "pt": _tags(f).get("place"), "x": f["geometry"]["coordinates"][0], "y": f["geometry"]["coordinates"][1]}
            for f in set_f if f["geometry"]["type"] == "Point" and _tags(f).get("name")]
    counts = count_within(bld_pts, [(s["x"], s["y"]) for s in sets], CFG.building_radius_m)
    with admin_engine().begin() as c:
        e = ev.id
        for t in ("roads", "buildings", "settlements", "hospitals"):
            if t == "settlements":
                c.execute(text("DELETE FROM reachability WHERE event_id=:e"), {"e": e})
            c.execute(text(f"DELETE FROM {t} WHERE event_id=:e"), {"e": e})
        c.execute(text("DELETE FROM bridge_criticality WHERE event_id=:e"), {"e": e})
        base = next_ids(c, "roads", len(pieces))
        rows = []
        for i, p in enumerate(pieces):
            p.road_id = base + i
            rows.append({"id": p.road_id, "e": e, "osm": p.osm_id, "n": p.name, "cl": p.road_class, "len": p.length_m,
                         "sp": CFG.speeds_kph.get(p.road_class), "tm": p.travel_min, "ow": p.oneway,
                         "sn": node_id(p.source), "tn": node_id(p.target), "br": p.is_bridge,
                         "wkt": "LINESTRING(" + ",".join(f"{x / SNAP:.6f} {y / SNAP:.6f}" for x, y in p.coords) + ")"})
        for b in _batches(rows):
            c.execute(text("INSERT INTO roads (id, event_id, osm_id, name, road_class, length_m, speed_kph, travel_min, oneway, source_node, "
                           "target_node, is_bridge, geom) VALUES (:id,:e,:osm,:n,:cl,:len,:sp,:tm,:ow,:sn,:tn,:br,ST_SetSRID(ST_GeomFromText(:wkt),4326))"), b)
        for b in _batches([{**r, "e": e} for r in bld_rows]):
            c.execute(text("INSERT INTO buildings (event_id, osm_id, geom) VALUES (:e,:osm,ST_SetSRID(ST_GeomFromText(:wkt),4326))"), b)
        for s, n in zip(sets, counts):
            c.execute(text("INSERT INTO settlements (event_id, osm_id, name, name_hi, place_type, building_count, geom) "
                           "VALUES (:e,:o,:n,:h,:p,:b,ST_SetSRID(ST_MakePoint(:x,:y),4326))"),
                      {"e": e, "o": s["osm"], "n": s["name"], "h": s["hi"], "p": s["pt"], "b": n, "x": s["x"], "y": s["y"]})
        for h in hosp_pts:
            c.execute(text("INSERT INTO hospitals (event_id, osm_id, name, facility_type, geom) VALUES (:e,:o,:n,:f,ST_SetSRID(ST_GeomFromText(:w),4326))"),
                      {"e": e, "o": h["osm"], "n": h["name"], "f": h["ft"], "w": h["wkt"]})
        _intersect(c, e)
    return f"{len(pieces)} road pieces, {len(bld_rows)} buildings, {len(sets)} settlements, {len(hosp_pts)} hospitals"


def _intersect(c: Any, e: int) -> None:
    """Flood impact. high or medium cuts roads and marks buildings; low is recorded only."""
    conf = ("CASE MAX(CASE f.confidence WHEN 'high' THEN 3 WHEN 'medium' THEN 2 ELSE 1 END) "
            "WHEN 3 THEN 'high' WHEN 2 THEN 'medium' ELSE 'low' END")
    c.execute(text(
        f"UPDATE roads r SET flood_conf = x.c FROM (SELECT r2.id, {conf} AS c FROM roads r2 JOIN flood_extent f "
        "ON f.event_id = r2.event_id AND f.kind = 'flood' AND ST_DWithin(r2.geom, f.geom, :b) "
        "WHERE r2.event_id = :e GROUP BY r2.id) x WHERE r.id = x.id"), {"e": e, "b": BUFFER_DEG})
    c.execute(text(
        "UPDATE roads SET flooded = COALESCE(flood_conf IN ('high','medium'), false), "
        "bridge_status = CASE WHEN is_bridge THEN CASE WHEN flood_conf IN ('high','medium') THEN 'likely_impacted' "
        "ELSE 'operational' END END WHERE event_id = :e"), {"e": e})
    c.execute(text(
        f"UPDATE buildings b SET flood_conf = x.c FROM (SELECT b2.id, {conf} AS c "
        "FROM buildings b2 JOIN flood_extent f ON f.event_id = b2.event_id AND f.kind = 'flood' "
        "AND ST_Intersects(b2.geom, f.geom) WHERE b2.event_id = :e GROUP BY b2.id) x WHERE b.id = x.id"), {"e": e})
    c.execute(text("UPDATE buildings SET affected = COALESCE(flood_conf IN ('high','medium'), false) WHERE event_id = :e"), {"e": e})

def network(ev: EventRow) -> str:
    with admin_engine().begin() as c:
        e = ev.id
        rr = c.execute(text("SELECT id, osm_id, road_class, name, oneway, is_bridge, travel_min, length_m, flooded, ST_AsGeoJSON(geom) "
                            "FROM roads WHERE event_id=:e ORDER BY id"), {"e": e}).all()
        if not rr:
            raise StepError("NO_ROAD_DATA", "no roads loaded; run impact first")
        pieces: list[Piece] = []
        flooded_idx: set[int] = set()
        for i, r in enumerate(rr):
            coords = [snap(x, y) for x, y in json.loads(r[9])["coordinates"]]
            pieces.append(Piece(r[1], coords, r[2], r[3], r[4], r[5], float(r[7]), coords[0], coords[-1], float(r[6]), r[0]))
            if r[8]:
                flooded_idx.add(i)
        g = build_graph(pieces)
        sets = c.execute(text("SELECT id, ST_X(geom), ST_Y(geom), building_count FROM settlements WHERE event_id=:e ORDER BY id"), {"e": e}).all()
        hosp = c.execute(text("SELECT id, ST_X(geom), ST_Y(geom) FROM hospitals WHERE event_id=:e ORDER BY id"), {"e": e}).all()
        s_nodes_list = nearest_nodes(g, [(s[1], s[2]) for s in sets], CFG.snap_m)
        h_nodes_list = nearest_nodes(g, [(h[1], h[2]) for h in hosp], CFG.snap_m)
        h_nodes = sorted({n for n in h_nodes_list if n is not None})
        if not h_nodes:
            raise StepError("NO_HOSPITAL_IN_AREA", "no hospital within 500 m of the road network")
        node_h = {n: h[0] for h, n in zip(hosp, h_nodes_list) if n is not None}
        s_nodes = {s[0]: n for s, n in zip(sets, s_nodes_list)}
        for s, n in zip(sets, s_nodes_list):
            c.execute(text("UPDATE settlements SET snapped_node=:n WHERE id=:i"), {"n": n, "i": s[0]})
        for h, n in zip(hosp, h_nodes_list):
            c.execute(text("UPDATE hospitals SET snapped_node=:n WHERE id=:i"), {"n": n, "i": h[0]})
        reach = reachability(g, s_nodes, h_nodes, flooded_idx)
        c.execute(text("DELETE FROM reachability WHERE event_id=:e"), {"e": e})
        for sid, r in reach.items():
            route = None
            if r.status in ("unreachable", "delayed") and r.route_pieces:
                lines = [[(x / SNAP, y / SNAP) for x, y in g.pieces[p].coords] for p in r.route_pieces]
                route = MultiLineString(lines).wkt
            c.execute(text("INSERT INTO reachability (event_id, settlement_id, hospital_id, pre_minutes, post_minutes, status, broken_route) "
                           "VALUES (:e,:s,:h,:a,:b,:st, ST_SetSRID(ST_GeomFromText(CAST(:w AS text)),4326))"),
                      {"e": e, "s": sid, "h": node_h.get(r.hospital_node) if r.hospital_node is not None else None,
                       "a": r.pre, "b": r.post, "st": r.status, "w": route})
        bsets = {s[0]: s[3] for s in sets}
        scores = bridge_index(g, s_nodes, bsets, h_nodes, flooded_idx)
        for b in scores:
            ps = [g.pieces[i] for i in b.piece_ids]
            geom = MultiLineString([[(x / SNAP, y / SNAP) for x, y in p.coords] for p in ps]).wkt
            nm = next((p.name for p in ps if p.name), None)
            c.execute(text("INSERT INTO bridge_criticality (event_id, osm_way_id, name, road_ids, people_isolated, settlements_isolated, "
                           "people_restorable, bridge_status, rank, geom) VALUES (:e,:w,:n,:ids,:p,:s,:r,:st,:rk,ST_SetSRID(ST_GeomFromText(:g),4326))"),
                      {"e": e, "w": b.osm_way_id, "n": nm, "ids": [p.road_id for p in ps], "p": b.people_isolated,
                       "s": b.settlements_isolated, "r": b.people_restorable, "st": b.status, "rk": b.rank, "g": geom})
        counts: dict[str, int] = {}
        for r in reach.values():
            counts[r.status] = counts.get(r.status, 0) + 1
    return f"reachability {counts}; {len(scores)} bridges ranked"