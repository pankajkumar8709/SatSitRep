"""Deterministic one-page sitrep (HTML -> PDF). Labels from i18n, numbers from logged SQL."""
from __future__ import annotations

import html
import json
import math
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text

from app.copilot.executor import execute_guarded
from app.copilot.protocol import QueryResult, format_date, format_value, indian_group
from app.db.session import api_engine
from app.i18n import t

TOP_BRIDGES = 5
MAX_SETTLEMENTS = 8


def _e(s: Any) -> str:
    return html.escape("" if s is None else str(s))


def _fmt(col: str, v: Any) -> str:
    val, unit = format_value(col, v)
    return f"{val} {unit}".strip()


def gather(event_id: int, lang: str) -> dict[str, Any]:
    """Run the fixed sitrep queries. Every number in the page comes from these results."""
    q = lambda sql, p: execute_guarded(event_id, sql, p, "sitrep", lang)  # noqa: E731
    stats = q("SELECT flooded_km2, damaged_road_km, affected_buildings, flooded_bridges, unreachable_settlements FROM v_event_stats", "sitrep:stats")
    bridges = q(f"SELECT rank, COALESCE(name, 'OSM way ' || osm_way_id::text) AS name, people_isolated, settlements_isolated, people_restorable, bridge_status "
                f"FROM v_bridges ORDER BY rank LIMIT {TOP_BRIDGES}", "sitrep:bridges")
    cut = q(f"SELECT name, name_hi, building_count, pre_minutes, post_minutes, status FROM v_settlements "
            f"WHERE status = 'unreachable' ORDER BY building_count DESC, name LIMIT {MAX_SETTLEMENTS}", "sitrep:cutoff")
    scenes = q("SELECT sensor, role, acquired_at, relative_orbit, direction FROM v_scenes ORDER BY acquired_at", "sitrep:scenes")
    with api_engine().connect() as c:
        ev = c.execute(text("SELECT id, name, name_hi, region, event_date, ST_XMin(bbox) a, ST_YMin(bbox) b, ST_XMax(bbox) c, ST_YMax(bbox) d "
                            "FROM events WHERE id=:i"), {"i": event_id}).mappings().first()
    if ev is None:
        raise LookupError("event")
    return {"event": dict(ev), "stats": stats, "bridges": bridges, "cut": cut, "scenes": scenes,
            "query_ids": [r.query_id for r in (stats, bridges, cut, scenes)]}


def _svg_map(event_id: int, bbox: tuple[float, float, float, float], bridge_pts: list[tuple[float, float, int]]) -> str:
    minx, miny, maxx, maxy = bbox
    w, h = 300.0, 220.0
    k = math.cos(math.radians((miny + maxy) / 2))
    dx, dy = (maxx - minx) * k, (maxy - miny)
    s = min(w / dx, h / dy)
    ox, oy = (w - dx * s) / 2, (h - dy * s) / 2

    def pt(x: float, y: float) -> tuple[float, float]:
        return ox + (x - minx) * k * s, oy + (maxy - y) * s

    def path(geom: dict[str, Any]) -> str:
        t_ = geom["type"]
        polys = geom["coordinates"] if t_ == "MultiPolygon" else [geom["coordinates"]] if t_ == "Polygon" else []
        lines = geom["coordinates"] if t_ == "MultiLineString" else [geom["coordinates"]] if t_ == "LineString" else []
        d = []
        for poly in polys:
            for ring in poly:
                d.append("M" + "L".join(f"{pt(x, y)[0]:.1f},{pt(x, y)[1]:.1f}" for x, y in ring) + "Z")
        for ln in lines:
            d.append("M" + "L".join(f"{pt(x, y)[0]:.1f},{pt(x, y)[1]:.1f}" for x, y in ln))
        return "".join(d)

    with api_engine().connect() as c:
        flood = c.execute(text("SELECT ST_AsGeoJSON(ST_SimplifyPreserveTopology(ST_Collect(geom), 0.0003)) FROM flood_extent "
                               "WHERE event_id=:e AND kind='flood' AND confidence IN ('high','medium')"), {"e": event_id}).scalar()
        roads = c.execute(text("SELECT ST_AsGeoJSON(ST_SimplifyPreserveTopology(ST_Collect(geom), 0.0003)) FROM roads "
                               "WHERE event_id=:e AND flooded"), {"e": event_id}).scalar()
        cut = c.execute(text("SELECT ST_X(s.geom), ST_Y(s.geom) FROM settlements s JOIN reachability r ON r.settlement_id=s.id "
                             "WHERE s.event_id=:e AND r.status='unreachable' LIMIT 60"), {"e": event_id}).all()
    out = [f'<rect x="0" y="0" width="{w}" height="{h}" fill="#fff" stroke="#000" stroke-width="1"/>']
    if flood:
        out.append(f'<path d="{path(json.loads(flood))}" fill="#999" fill-opacity="0.7" stroke="#000" stroke-width="0.4"/>')
    if roads:
        out.append(f'<path d="{path(json.loads(roads))}" fill="none" stroke="#000" stroke-width="1.2" stroke-dasharray="3 2"/>')
    for x, y in cut:
        px, py = pt(float(x), float(y))
        out.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3" fill="#fff" stroke="#000" stroke-width="1.2"/>')
    for x, y, rank in bridge_pts:
        px, py = pt(x, y)
        out.append(f'<rect x="{px - 6:.1f}" y="{py - 6:.1f}" width="12" height="12" fill="#000"/>'
                   f'<text x="{px:.1f}" y="{py + 3.5:.1f}" font-size="9" fill="#fff" text-anchor="middle" font-weight="700">{rank}</text>')
    return f'<svg viewBox="0 0 {w:.0f} {h:.0f}" width="300" height="220" xmlns="http://www.w3.org/2000/svg">{"".join(out)}</svg>'


def _bridge_points(event_id: int, ids_rank: list[int]) -> list[tuple[float, float, int]]:
    if not ids_rank:
        return []
    with api_engine().connect() as c:
        rows = c.execute(text("SELECT rank, ST_X(ST_Centroid(geom)), ST_Y(ST_Centroid(geom)) FROM bridge_criticality "
                              "WHERE event_id=:e AND rank = ANY(:r)"), {"e": event_id, "r": ids_rank}).all()
    return [(float(x), float(y), int(rk)) for rk, x, y in rows]


def _table(headers: list[str], body: list[list[str]]) -> str:
    th = "".join(f"<th>{_e(h)}</th>" for h in headers)
    tr = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in body)
    return f"<table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table>"


def build_html(event_id: int, lang: str, assessment_html: str = "") -> tuple[str, list[int]]:
    lang = "hi" if lang == "hi" else "en"
    d = gather(event_id, lang)
    ev, stats = d["event"], d["stats"]
    name = (ev["name_hi"] if lang == "hi" and ev.get("name_hi") else ev["name"])
    cols = stats.columns
    row = stats.rows[0] if stats.rows else [None] * len(cols)
    sv = dict(zip(cols, row))
    figs = [("flooded_km2", "sitrep.flooded_km2"), ("damaged_road_km", "sitrep.damaged_road_km"),
            ("affected_buildings", "sitrep.affected_buildings"), ("flooded_bridges", "sitrep.flooded_bridges")]
    figs_html = "".join(
        f'<div class="fig"><div class="lab">{_e(t(lang, k))}</div><div class="num">{_e(_fmt(c, sv.get(c)))}</div></div>' for c, k in figs)

    b = d["bridges"]
    bc = {c: i for i, c in enumerate(b.columns)}
    b_rows = []
    for r in b.rows:
        st = r[bc["bridge_status"]]
        b_rows.append([_e(r[bc["rank"]]), _e(r[bc["name"]]), _e(indian_group(int(r[bc["people_isolated"]]))),
                       _e(r[bc["settlements_isolated"]]), _e(t(lang, f"status.{st}")),
                       _e(indian_group(int(r[bc["people_restorable"]])) if r[bc["people_restorable"]] is not None else "-")])
    b_tbl = _table([t(lang, "sitrep.bridge") and "#", t(lang, "sitrep.bridge"), t(lang, "sitrep.people"), t(lang, "sitrep.settlements"),
                    t(lang, "sitrep.status"), t(lang, "sitrep.restorable")], b_rows) if b_rows else f"<p>{_e(t(lang, 'sitrep.none'))}</p>"

    c = d["cut"]
    cc = {x: i for i, x in enumerate(c.columns)}
    c_rows = []
    for r in c.rows:
        nm = r[cc["name_hi"]] if lang == "hi" and r[cc["name_hi"]] else r[cc["name"]]
        pre = r[cc["pre_minutes"]]
        c_rows.append([_e(nm), _e(indian_group(int(r[cc["building_count"]]))), _e(indian_group(round(float(pre))) if pre is not None else "-"),
                       _e(t(lang, "status.unreachable"))])
    total_unreach = sv.get("unreachable_settlements") or 0
    more = int(total_unreach) - len(c_rows)
    more_html = f'<p class="more">+{indian_group(more)} {_e(t(lang, "sitrep.more"))}</p>' if more > 0 else ""
    c_tbl = (_table([t(lang, "sitrep.settlements"), t(lang, "sitrep.buildings"), t(lang, "sitrep.pre"), t(lang, "sitrep.post")], c_rows)
             + more_html) if c_rows else f"<p>{_e(t(lang, 'sitrep.none'))}</p>"

    s = d["scenes"]
    sc = {x: i for i, x in enumerate(s.columns)}
    scene_txt = "; ".join(
        f"{r[sc['sensor']]} {t(lang, 'role.' + str(r[sc['role']]))} {format_value('acquired_at', r[sc['acquired_at']], lang)[0]}"
        + (f" ({r[sc['direction']]} {r[sc['relative_orbit']]})" if r[sc["relative_orbit"]] is not None else "") for r in s.rows)

    bbox = (float(ev["a"]), float(ev["b"]), float(ev["c"]), float(ev["d"]))
    ranks = [int(r[bc["rank"]]) for r in b.rows]
    svg = _svg_map(event_id, bbox, _bridge_points(event_id, ranks))
    ev_date = format_date(ev["event_date"], lang)
    gen = datetime.now(timezone.utc).strftime("%d %b %Y %H:%M UTC")
    qids = ", ".join(str(q) for q in d["query_ids"])
    page = f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><style>
@page {{ size: A4; margin: 9mm; }}
* {{ box-sizing: border-box; }}
body {{ font-family: 'IBM Plex Sans','Noto Sans Devanagari','Noto Sans',sans-serif; font-size: 8.6pt; color:#000; margin:0; line-height:1.3; }}
h1 {{ font-size: 15pt; margin:0; }} h2 {{ font-size: 9.5pt; margin: 7px 0 3px; border-bottom: 1.2px solid #000; padding-bottom:1px; }}
.head {{ display:flex; justify-content:space-between; align-items:flex-end; border-bottom:2.5px solid #000; padding-bottom:4px; }}
.figs {{ display:flex; gap:6px; margin-top:6px; }} .fig {{ flex:1; border:1.5px solid #000; padding:4px 6px; }}
.lab {{ font-size:7.6pt; text-transform:uppercase; letter-spacing:.03em; }} .num {{ font-size:19pt; font-weight:700; font-variant-numeric: tabular-nums; }}
.row {{ display:flex; gap:10px; margin-top:6px; }} .col {{ flex:1; min-width:0; }}
table {{ width:100%; border-collapse:collapse; }} th,td {{ border:1px solid #000; padding:2px 4px; text-align:left; vertical-align:top; }}
th {{ background:#ddd; font-size:7.6pt; }} .more {{ margin:2px 0; font-style:italic; }}
.small {{ font-size:7.6pt; }} .foot {{ margin-top:6px; border-top:1px solid #000; padding-top:3px; font-size:7.2pt; }}
</style></head><body>
<div class="head"><div><h1>{_e(t(lang, 'sitrep.title'))}: {_e(name)}</h1>
<div>{_e(t(lang, 'sitrep.event_date'))}: {_e(ev_date)}</div></div><div class="small">SatSitRep</div></div>
<h2>{_e(t(lang, 'sitrep.key_figures'))}</h2><div class="figs">{figs_html}</div>
<div class="row"><div class="col" style="flex:0 0 305px">{svg}</div>
<div class="col"><h2 style="margin-top:0">{_e(t(lang, 'sitrep.top_bridges'))}</h2>{b_tbl}</div></div>
<h2>{_e(t(lang, 'sitrep.isolated_settlements'))}</h2>{c_tbl}
{('<h2>' + _e(t(lang, 'sitrep.assessment')) + '</h2>' + assessment_html) if assessment_html else ''}
<h2>{_e(t(lang, 'sitrep.data'))}</h2><div class="small">{_e(scene_txt)}</div>
<div class="small" style="margin-top:3px">{_e(t(lang, 'sitrep.method'))}</div>
<div class="small" style="margin-top:3px"><b>{_e(t(lang, 'sitrep.limits'))}</b></div>
<div class="foot">{_e(t(lang, 'sitrep.queries'))}: {_e(qids)} | {_e(t(lang, 'sitrep.generated'))}: {_e(gen)}</div>
</body></html>"""
    return page, d["query_ids"]


def build_pdf(event_id: int, lang: str) -> bytes:
    from weasyprint import HTML  # imported lazily so tests do not need Pango

    page, qids = build_html(event_id, lang)
    pdf = HTML(string=page).write_pdf()
    with api_engine().begin() as c:
        c.execute(text("INSERT INTO sitreps (event_id, lang, query_ids) VALUES (:e,:l,:q)"), {"e": event_id, "l": lang, "q": qids})
    return pdf


__all__ = ["build_html", "build_pdf", "QueryResult"]
