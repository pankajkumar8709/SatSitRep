"""SatSitRep API. Light dependencies only: no rasterio, geopandas or torch here."""

import json
import os
import threading
from typing import Any

from fastapi import FastAPI, Header, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from sqlalchemy import text

from app.api.reach import BANDS_MIN, BUFFER_M, Piece, band_road_ids, minutes_to_hospital, snap_points
from app.config import get_settings
from app.copilot import agent as copilot_agent
from app.copilot import llm
from app.copilot.canned import CANNED
from app.copilot.executor import execute_guarded, json_safe
from app.copilot.protocol import QueryResult
from app.db.session import api_engine
from app.i18n import t
from app.pipeline.notes import split_note

settings = get_settings()
def _client_ip(request: Request) -> str:
    """Behind the Hugging Face or Cloudflare proxy every request comes from the proxy address. The proxy appends the real client
    address to X-Forwarded-For, so the rightmost entry is the one a caller cannot forge."""
    hdr = os.environ.get("CLIENT_IP_HEADER", "").strip().lower()   # e.g. true-client-ip on hosts whose edge sets it
    if hdr and request.headers.get(hdr):
        return request.headers[hdr].strip()
    fwd = request.headers.get("x-forwarded-for", "")
    return fwd.split(",")[-1].strip() if fwd else get_remote_address(request)


limiter = Limiter(key_func=_client_ip)
app = FastAPI(title="SatSitRep API")
app.state.limiter = limiter
app.add_middleware(GZipMiddleware, minimum_size=800)
app.add_middleware(
    CORSMiddleware, allow_origins=settings.allowed_origins, allow_methods=["GET", "POST"],
    allow_headers=["*"], expose_headers=["X-Total-Features"],
)


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, action: str = "") -> None:
        self.status, self.code, self.message, self.action = status, code, message, action


@app.exception_handler(ApiError)
async def _api_error(_: Request, e: ApiError) -> JSONResponse:
    return JSONResponse({"error": {"code": e.code, "message": e.message, "action": e.action}}, status_code=e.status)


@app.exception_handler(RateLimitExceeded)
async def _rate(_: Request, __: RateLimitExceeded) -> JSONResponse:
    return JSONResponse({"error": {"code": "RATE_LIMITED", "message": t("en", "error.RATE_LIMITED"),
                                   "action": "Wait a minute and retry."}}, status_code=429)


# ---------- helpers ----------
def resolve_event(ref: str) -> dict[str, Any]:
    with api_engine().connect() as c:
        if ref.isdigit():
            row = c.execute(text("SELECT * FROM events WHERE id=:i"), {"i": int(ref)}).mappings().first()
        else:
            row = c.execute(text("SELECT * FROM events WHERE slug=:s"), {"s": ref}).mappings().first()
    if row is None:
        raise ApiError(404, "NOT_FOUND", t("en", "error.NOT_FOUND"), "Open the event list.")
    return dict(row)


def as_dicts(res: QueryResult) -> list[dict[str, Any]]:
    return [{col: json_safe(v) for col, v in zip(res.columns, r)} for r in res.rows]


def feature_collection(sql: str, params: dict[str, Any]) -> dict[str, Any]:
    """SQL must return columns: props (jsonb), geom (geojson text)."""
    with api_engine().connect() as c:
        rows = c.execute(text(sql), params).all()
    feats = [{"type": "Feature", "properties": r[0], "geometry": json.loads(r[1])} for r in rows if r[1]]
    return {"type": "FeatureCollection", "features": feats}


# ---------- health & events ----------
@app.get("/health")
def health() -> dict[str, Any]:
    db = True
    try:
        with api_engine().connect() as c:
            c.execute(text("SELECT 1"))
    except Exception:
        db = False
    return {"status": "ok", "db": db, "llm": llm.llm_status()}


def _stats(event_id: int, lang: str = "en") -> dict[str, Any]:
    res = execute_guarded(
        event_id,
        "SELECT flooded_km2, damaged_road_km, affected_buildings, flooded_bridges, unreachable_settlements, delayed_settlements FROM v_event_stats",
        "api:stats", "", lang)
    row = as_dicts(res)[0] if res.rows else {}
    return {"query_id": res.query_id, **row}


@app.get("/events")
def list_events() -> list[dict[str, Any]]:
    with api_engine().connect() as c:
        evs = c.execute(text("SELECT id, slug, name, name_hi, region, event_date, status, "
                             "ST_XMin(bbox) AS min_lon, ST_YMin(bbox) AS min_lat, ST_XMax(bbox) AS max_lon, ST_YMax(bbox) AS max_lat "
                             "FROM events ORDER BY event_date DESC")).mappings().all()
    out = []
    for e in evs:
        d = {k: json_safe(v) for k, v in e.items()}
        d["bbox"] = [d.pop("min_lon"), d.pop("min_lat"), d.pop("max_lon"), d.pop("max_lat")]
        try:
            d["stats"] = _stats(int(e["id"])) if e["status"] == "ready" else None
        except Exception:
            d["stats"] = None
        out.append(d)
    return out


@app.get("/events/{ref}")
def get_event(ref: str) -> dict[str, Any]:
    ev = resolve_event(ref)
    with api_engine().connect() as c:
        sc = c.execute(text("SELECT sensor, role, acquired_at, relative_orbit, direction, selection_reason FROM scenes "
                            "WHERE event_id=:e ORDER BY acquired_at"), {"e": ev["id"]}).mappings().all()
        bb = c.execute(text("SELECT ST_XMin(bbox) a, ST_YMin(bbox) b, ST_XMax(bbox) c, ST_YMax(bbox) d FROM events WHERE id=:e"),
                       {"e": ev["id"]}).first()
    return {"id": ev["id"], "slug": ev["slug"], "name": ev["name"], "name_hi": ev["name_hi"], "region": ev["region"],
            "event_date": json_safe(ev["event_date"]), "status": ev["status"],
            "bbox": [float(x) for x in bb] if bb else None,
            "scenes": [{k: json_safe(v) for k, v in s.items()} for s in sc]}


@app.get("/events/{ref}/stats")
def event_stats(ref: str) -> dict[str, Any]:
    ev = resolve_event(ref)
    return _stats(int(ev["id"]))


# ---------- layers ----------
LAYER_SQL = {
    "flood": ("SELECT jsonb_build_object('kind', kind, 'confidence', confidence, 'area_km2', area_km2) AS props, "
              "ST_AsGeoJSON(ST_SimplifyPreserveTopology(geom, 0.00008), 5) AS geom FROM flood_extent WHERE event_id=:e AND kind='flood'"),
    "debris": ("SELECT jsonb_build_object('kind', kind, 'confidence', confidence, 'area_km2', area_km2) AS props, "
               "ST_AsGeoJSON(ST_SimplifyPreserveTopology(geom, 0.0001), 5) AS geom FROM flood_extent WHERE event_id=:e AND kind='debris_candidate'"),
    "roads": ("SELECT jsonb_build_object('road_class', road_class, 'name', name, 'flooded', flooded, 'is_bridge', is_bridge) AS props, "
              "ST_AsGeoJSON(ST_SimplifyPreserveTopology(geom, 0.00005), 5) AS geom FROM roads WHERE event_id=:e "
              "AND (flooded OR is_bridge OR road_class IN ('motorway','trunk','primary','secondary','tertiary'))"),
    "bridges": ("SELECT jsonb_build_object('bridge_id', id, 'rank', rank, 'name', name, 'people_isolated', people_isolated, "
                "'settlements_isolated', settlements_isolated, 'people_restorable', people_restorable, 'status', bridge_status, "
                "'lon', ST_X(ST_Centroid(geom)), 'lat', ST_Y(ST_Centroid(geom))) AS props, "
                "ST_AsGeoJSON(ST_SimplifyPreserveTopology(geom, 0.00003), 5) AS geom FROM bridge_criticality WHERE event_id=:e ORDER BY rank"),
    "settlements": ("SELECT jsonb_build_object('settlement_id', s.id, 'name', s.name, 'name_hi', s.name_hi, 'building_count', s.building_count, "
                    "'status', COALESCE(r.status, 'no_road_data')) AS props, ST_AsGeoJSON(s.geom, 5) AS geom "
                    "FROM settlements s LEFT JOIN reachability r ON r.settlement_id = s.id WHERE s.event_id=:e"),
    "hospitals": ("SELECT jsonb_build_object('name', name, 'facility_type', facility_type) AS props, ST_AsGeoJSON(geom, 5) AS geom "
                  "FROM hospitals WHERE event_id=:e"),
}
BUILDINGS_SQL = (
    "SELECT jsonb_build_object('affected', b.affected) AS props, ST_AsGeoJSON(b.geom, 5) AS geom FROM buildings b "
    "WHERE b.event_id=:e AND (b.affected OR EXISTS (SELECT 1 FROM flood_extent f WHERE f.event_id=b.event_id AND f.kind='flood' "
    "AND ST_DWithin(f.geom::geography, b.geom::geography, 2000))) LIMIT 20000")


@app.get("/events/{ref}/layers/{layer}")
def layer(ref: str, layer: str, response: Response) -> dict[str, Any]:
    ev = resolve_event(ref)
    if layer == "buildings":
        fc = feature_collection(BUILDINGS_SQL, {"e": ev["id"]})
        with api_engine().connect() as c:
            total = c.execute(text("SELECT COUNT(*) FROM buildings WHERE event_id=:e"), {"e": ev["id"]}).scalar()
        response.headers["X-Total-Features"] = str(total)
        response.headers["Cache-Control"] = "public, max-age=300"
        return fc
    if layer not in LAYER_SQL:
        raise ApiError(404, "NOT_FOUND", t("en", "error.NOT_FOUND"), "Choose a listed layer.")
    fc = feature_collection(LAYER_SQL[layer], {"e": ev["id"]})
    response.headers["X-Total-Features"] = str(len(fc["features"]))
    response.headers["Cache-Control"] = "public, max-age=300"
    return fc


_REACH_CACHE: dict[tuple[int, str], bytes] = {}      # pre-serialised JSON: re-encoding 1 MB of coordinates per request is slow


def _reach_compute(event_id: int, mode: str) -> bytes:
    post = mode == "post"
    feats: list[dict[str, Any]] = []
    with api_engine().connect() as c:
        pieces = [Piece(int(r[0]), int(r[1]), int(r[2]), float(r[3]), bool(r[4]), bool(r[5])) for r in c.execute(
            text("SELECT id, source_node, target_node, travel_min, COALESCE(oneway,false), COALESCE(flooded,false) FROM roads "
                 "WHERE event_id=:e AND travel_min IS NOT NULL AND source_node IS NOT NULL AND target_node IS NOT NULL"), {"e": event_id})]
        nodes: dict[int, tuple[float, float]] = {}
        for sn, tn, sx, sy, tx, ty in c.execute(text(
                "SELECT source_node, target_node, ST_X(ST_StartPoint(geom)), ST_Y(ST_StartPoint(geom)), ST_X(ST_EndPoint(geom)), "
                "ST_Y(ST_EndPoint(geom)) FROM roads WHERE event_id=:e AND source_node IS NOT NULL AND target_node IS NOT NULL"), {"e": event_id}):
            nodes[int(sn)], nodes[int(tn)] = (float(sx), float(sy)), (float(tx), float(ty))
        hpts = [(float(r[0]), float(r[1])) for r in c.execute(text("SELECT ST_X(geom), ST_Y(geom) FROM hospitals WHERE event_id=:e"), {"e": event_id})]
        dist = minutes_to_hospital(pieces, snap_points(nodes, hpts), post)
        for m in sorted(BANDS_MIN, reverse=True):
            ids = band_road_ids(pieces, dist, post, m)
            if not ids:
                continue
            g = c.execute(text("SELECT ST_AsGeoJSON(ST_SimplifyPreserveTopology(ST_Union(ST_Buffer(ST_SnapToGrid(geom, 0.001), :b, 'quad_segs=1')), 0.0004), 4) "
                               "FROM roads WHERE id = ANY(:ids)"), {"b": BUFFER_M / 111_320.0, "ids": ids}).scalar()
            if g:
                feats.append({"type": "Feature", "properties": {"minutes": m, "mode": mode}, "geometry": json.loads(g)})
    return json.dumps({"type": "FeatureCollection", "features": feats}, separators=(",", ":")).encode()


@app.get("/events/{ref}/reach")
def reach(ref: str, mode: str = Query("post", pattern="^(pre|post)$")) -> Response:
    """Travel-time bands to the nearest hospital, largest band first. mode=post removes flooded road pieces."""
    ev = resolve_event(ref)
    key = (int(ev["id"]), mode)
    if key not in _REACH_CACHE:
        _REACH_CACHE[key] = _reach_compute(*key)   # roads change only when the pipeline re-runs; restart the API after that
    return Response(_REACH_CACHE[key], media_type="application/json", headers={"Cache-Control": "public, max-age=300"})


def _warm_reach() -> None:
    """Compute every event's bands once in the background so the first map view does not wait."""
    try:
        with api_engine().connect() as c:
            ids = [int(r[0]) for r in c.execute(text("SELECT id FROM events WHERE status='ready' ORDER BY id"))]
        for i in ids:
            for mode in ("post", "pre"):
                if (i, mode) not in _REACH_CACHE:
                    _REACH_CACHE[(i, mode)] = _reach_compute(i, mode)
    except Exception:  # noqa: BLE001 - warming is best effort; the endpoint computes on demand
        pass


@app.on_event("startup")
def _startup_warm() -> None:
    if os.environ.get("WARM_REACH", "1") == "0":   # small hosts (512 MB): compute bands on first request instead
        return
    threading.Thread(target=_warm_reach, daemon=True).start()


# ---------- cut-off & bridges ----------
@app.get("/events/{ref}/cutoff")
def cutoff(ref: str) -> dict[str, Any]:
    ev = resolve_event(ref)
    res = execute_guarded(
        int(ev["id"]),
        "SELECT settlement_id, name, name_hi, building_count, status, pre_minutes, post_minutes, nearest_hospital, lon, lat "
        "FROM v_settlements WHERE status IN ('unreachable','delayed','no_road_data') "
        "ORDER BY CASE status WHEN 'unreachable' THEN 0 WHEN 'delayed' THEN 1 ELSE 2 END, building_count DESC, name",
        "api:cutoff")
    with api_engine().connect() as c:
        routes = {r[0]: json.loads(r[1]) for r in c.execute(
            text("SELECT settlement_id, ST_AsGeoJSON(broken_route, 5) FROM reachability WHERE event_id=:e AND broken_route IS NOT NULL "
                 "AND status IN ('unreachable','delayed')"), {"e": ev["id"]}).all()}
    items = as_dicts(res)
    for it in items:
        it["route"] = routes.get(it["settlement_id"])
    return {"query_id": res.query_id, "items": items}


@app.get("/events/{ref}/bridges/ranked")
def bridges_ranked(ref: str, limit: int = Query(10, ge=1, le=50), sort: str = Query("criticality")) -> dict[str, Any]:
    ev = resolve_event(ref)
    order = ("people_restorable DESC NULLS LAST, rank" if sort == "repair" else "rank")
    where = "WHERE bridge_status IN ('likely_impacted','confirmed_destroyed') AND people_restorable > 0" if sort == "repair" else ""
    res = execute_guarded(
        int(ev["id"]),
        f"SELECT bridge_id, rank, COALESCE(name, 'OSM way ' || osm_way_id::text) AS name, bridge_status, people_isolated, "
        f"settlements_isolated, people_restorable, lon, lat FROM v_bridges {where} ORDER BY {order} LIMIT {int(limit)}",
        "api:bridges")
    return {"query_id": res.query_id, "items": as_dicts(res)}


@app.get("/events/{ref}/validation")
def validation(ref: str) -> dict[str, Any]:
    ev = resolve_event(ref)
    res = execute_guarded(
        int(ev["id"]),
        "SELECT reference_name, reference_date, iou, precision, recall, f1, failure_note FROM v_validation ORDER BY reference_date DESC NULLS LAST LIMIT 1",
        "api:validation")
    if not res.rows:
        return {"available": False}
    with api_engine().connect() as c:
        geo = c.execute(text("SELECT ST_AsGeoJSON(ST_SimplifyPreserveTopology(reference_geom, 0.00008), 5), ST_AsGeoJSON(failure_geom, 5) "
                             "FROM validation_runs WHERE event_id=:e ORDER BY id DESC LIMIT 1"), {"e": ev["id"]}).first()
        gap = c.execute(text("SELECT (SELECT reference_date FROM validation_runs WHERE event_id=:e ORDER BY id DESC LIMIT 1) - acquired_at::date "
                             "FROM scenes WHERE event_id=:e AND sensor='S1' AND role='post'"), {"e": ev["id"]}).scalar()
    row = as_dicts(res)[0]
    code, note = split_note(row.get("failure_note"))
    row["failure_note"], row["failure_code"] = note, code
    return {"available": True, "query_id": res.query_id, **row, "gap_days": None if gap is None else int(gap),
            "reference_geom": json.loads(geo[0]) if geo and geo[0] else None,
            "failure_geom": json.loads(geo[1]) if geo and geo[1] else None}


@app.get("/events/{ref}/agent-events")
def agent_events(ref: str) -> list[dict[str, Any]]:
    ev = resolve_event(ref)
    with api_engine().connect() as c:
        rows = c.execute(text("SELECT agent, step, status, message, duration_ms, created_at FROM agent_events WHERE event_id=:e "
                              "AND (step, run_id) IN (SELECT step, MAX(run_id) FROM agent_events WHERE event_id=:e GROUP BY step) ORDER BY id"),
                         {"e": ev["id"]}).mappings().all()
    return [{k: json_safe(v) for k, v in r.items()} for r in rows]


# ---------- copilot ----------
class AskBody(BaseModel):
    event_id: str
    question: str = Field(default="", max_length=400)
    lang: str = "en"
    question_key: str | None = None


@app.get("/copilot/suggestions")
def suggestions() -> list[dict[str, Any]]:
    return [{"key": c.key, "en": c.questions["en"], "hi": c.questions["hi"]} for c in CANNED]


@app.post("/copilot/ask")
@limiter.limit("20/minute;200/day")
def ask(request: Request, body: AskBody, x_access_code: str | None = Header(default=None)) -> dict[str, Any]:
    if settings.access_code and x_access_code != settings.access_code:
        raise ApiError(401, "ACCESS_CODE", "Access code required.", "Enter the access code.")
    ev = resolve_event(body.event_id)
    return copilot_agent.ask(int(ev["id"]), body.question, body.lang, body.question_key)


@app.get("/queries/{query_id}")
def get_query(query_id: int) -> dict[str, Any]:
    with api_engine().connect() as c:
        row = c.execute(text("SELECT id, purpose, sql, result, created_at FROM query_log WHERE id=:i"), {"i": query_id}).mappings().first()
    if row is None:
        raise ApiError(404, "NOT_FOUND", t("en", "error.NOT_FOUND"), "Check the query id.")
    return {k: json_safe(v) for k, v in row.items()}


# ---------- sitrep ----------
class SitrepBody(BaseModel):
    lang: str = "en"


@app.post("/events/{ref}/sitrep")
def sitrep_pdf(ref: str, body: SitrepBody) -> Response:
    from app.pdf.sitrep import build_pdf  # lazy: WeasyPrint needs system libraries

    ev = resolve_event(ref)
    lang = "hi" if body.lang == "hi" else "en"
    try:
        pdf = build_pdf(int(ev["id"]), lang)
    except (ImportError, OSError) as exc:   # WeasyPrint cannot load Pango or fonts on this host
        raise ApiError(501, "PDF_UNAVAILABLE", "PDF export is not available on this server.",
                       "Open the preview and use your browser Print, then Save as PDF.") from exc
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="sitrep-{ev["slug"]}-{lang}.pdf"'})


@app.get("/events/{ref}/sitrep/preview", response_class=HTMLResponse)
def sitrep_preview(ref: str, lang: str = "en") -> HTMLResponse:
    from app.pdf.sitrep import build_html

    ev = resolve_event(ref)
    page, _ = build_html(int(ev["id"]), "hi" if lang == "hi" else "en")
    return HTMLResponse(page)


@app.get("/events/{ref}/sitrep/text")
def sitrep_text(ref: str, lang: str = "en") -> dict[str, Any]:
    """Plain-text summary for WhatsApp or SMS (P2). Numbers come from the same logged stats query."""
    ev = resolve_event(ref)
    s = _stats(int(ev["id"]), lang)
    from app.copilot.protocol import format_value
    L = "hi" if lang == "hi" else "en"
    lines = [f"{t(L, 'sitrep.title')}: {ev['name_hi'] if L == 'hi' and ev['name_hi'] else ev['name']}",
             f"{t(L, 'sitrep.flooded_km2')}: {' '.join(format_value('flooded_km2', s['flooded_km2']))}",
             f"{t(L, 'sitrep.damaged_road_km')}: {' '.join(format_value('damaged_road_km', s['damaged_road_km']))}",
             f"{t(L, 'sitrep.affected_buildings')}: {format_value('affected_buildings', s['affected_buildings'])[0]}",
             f"{t(L, 'sitrep.flooded_bridges')}: {format_value('flooded_bridges', s['flooded_bridges'])[0]}",
             f"{t(L, 'sitrep.queries')}: {s['query_id']}"]
    return {"text": "\n".join(lines), "query_id": s["query_id"]}


# ---------- live runs (P1, local only) ----------
class RunBody(BaseModel):
    name: str = Field(max_length=120)
    event_date: str
    bbox: list[float] = Field(min_length=4, max_length=4)


@app.post("/runs")
def create_run(body: RunBody) -> dict[str, Any]:
    if os.environ.get("ENABLE_LIVE", "false").lower() != "true":
        raise ApiError(403, "LIVE_DISABLED", "Live runs are disabled on this server.", "Open a cached event.")
    from app.agents.orchestrator import create_event_and_run  # pipeline deps, local only

    run_id, event_id = create_event_and_run(body.name, body.event_date, body.bbox)
    return {"run_id": run_id, "event_id": event_id}


@app.get("/runs/{run_id}")
def get_run(run_id: int) -> dict[str, Any]:
    with api_engine().connect() as c:
        run = c.execute(text("SELECT id, event_id, status, started_at, finished_at FROM runs WHERE id=:r"), {"r": run_id}).mappings().first()
        if run is None:
            raise ApiError(404, "NOT_FOUND", t("en", "error.NOT_FOUND"), "Check the run id.")
        ev = c.execute(text("SELECT agent, step, status, message, duration_ms, created_at FROM agent_events WHERE run_id=:r ORDER BY id"),
                       {"r": run_id}).mappings().all()
        slug = c.execute(text("SELECT slug FROM events WHERE id=:e"), {"e": run["event_id"]}).scalar()
    return {**{k: json_safe(v) for k, v in run.items()}, "slug": slug,
            "events": [{k: json_safe(v) for k, v in e.items()} for e in ev]}


@app.post("/runs/{run_id}/retry")
def retry_run(run_id: int) -> dict[str, Any]:
    if os.environ.get("ENABLE_LIVE", "false").lower() != "true":
        raise ApiError(403, "LIVE_DISABLED", "Live runs are disabled on this server.", "Open a cached event.")
    from app.agents.orchestrator import retry_run as _retry

    threading.Thread(target=_retry, args=(run_id,), daemon=True).start()
    return {"run_id": run_id, "status": "running"}
