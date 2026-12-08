"""OpenStreetMap snapshot at the pre-event date through the Overpass API attic query `[date:"..."]` (trd.md section 4).

ohsome API v1 was retired (requests now redirect to the v2 migration guide) and v2 needs an API key, so Overpass is used:
free, no key, and it can return OSM as it was on a given date. Output is GeoJSON in the shape the network agent reads:
properties carry the OSM tags plus "@osmId" ("way/123")."""
from __future__ import annotations

import json
import re
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import requests

OVERPASS = "https://overpass-api.de/api/interpreter"
USER_AGENT = "SatSitRep/0.1 (flood decision support; hackathon project)"
ROAD_CLASSES = "motorway|trunk|primary|secondary|tertiary|unclassified|residential|service|track"

# Overpass QL bodies. {bb} is "south,west,north,east".
QUERIES = {
    "roads": f'way["highway"~"^({ROAD_CLASSES})$"]({{bb}}); out geom;',
    "buildings": 'way["building"]({bb}); out geom;',
    "hospitals": ('(nwr["amenity"~"^(hospital|clinic)$"]({bb}); nwr["healthcare"~"^(hospital|clinic)$"]({bb}););'
                  " out center;"),
    "settlements": 'node["place"~"^(city|town|village|hamlet|suburb)$"]({bb}); out;',
}


class OsmError(RuntimeError):
    code = "DOWNLOAD_FAILED"

    def __init__(self, message: str, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable


def _bb(bbox: tuple[float, float, float, float]) -> str:
    minx, miny, maxx, maxy = bbox
    return f"{miny:.6f},{minx:.6f},{maxy:.6f},{maxx:.6f}"


def build_query(kind: str, bbox: tuple[float, float, float, float], snapshot: date) -> str:
    return f'[out:json][timeout:300][maxsize:536870912][date:"{snapshot.isoformat()}T00:00:00Z"];' + QUERIES[kind].format(bb=_bb(bbox))


def to_features(kind: str, elements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert Overpass elements to GeoJSON features. Pure function (unit tested)."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for el in elements:
        oid = f'{el["type"]}/{el["id"]}'
        if oid in seen:
            continue
        tags = dict(el.get("tags") or {})
        geom: dict[str, Any] | None = None
        if kind == "roads" and el["type"] == "way":
            pts = [[p["lon"], p["lat"]] for p in el.get("geometry") or [] if p]
            if len(pts) >= 2:
                geom = {"type": "LineString", "coordinates": pts}
        elif kind == "buildings" and el["type"] == "way":
            pts = [[p["lon"], p["lat"]] for p in el.get("geometry") or [] if p]
            if len(pts) >= 4 and pts[0] == pts[-1]:  # closed ring only
                geom = {"type": "Polygon", "coordinates": [pts]}
        elif kind == "hospitals":
            if el["type"] == "node" and "lat" in el:
                geom = {"type": "Point", "coordinates": [el["lon"], el["lat"]]}
            elif el.get("center"):
                geom = {"type": "Point", "coordinates": [el["center"]["lon"], el["center"]["lat"]]}
        elif kind == "settlements" and el["type"] == "node" and "lat" in el:
            geom = {"type": "Point", "coordinates": [el["lon"], el["lat"]]}
        if geom is None:
            continue
        seen.add(oid)
        out.append({"type": "Feature", "properties": {**tags, "@osmId": oid}, "geometry": geom})
    return out


def fetch_layer(kind: str, bbox: tuple[float, float, float, float], snapshot: date, attempts: int = 4) -> list[dict[str, Any]]:
    query = build_query(kind, bbox, snapshot)
    last = ""
    for i in range(attempts):
        try:
            r = requests.post(OVERPASS, data={"data": query}, headers={"User-Agent": USER_AGENT}, timeout=360)
        except requests.RequestException as e:
            last = f"{type(e).__name__}"
        else:
            ctype = r.headers.get("content-type", "")
            if r.status_code == 200 and "json" in ctype:
                body = r.json()
                remark = body.get("remark", "")
                if "runtime error" in remark.lower():  # Overpass reports timeouts and size limits inside a 200
                    last = f"overpass remark: {remark[:150]}"
                else:
                    return to_features(kind, body.get("elements", []))
            elif r.status_code == 400:
                raise OsmError(f"overpass rejected the {kind} query: {r.text[:200]}", retryable=False)
            else:  # 429 too many requests, 504 server busy, or an HTML error page
                last = f"overpass {r.status_code} {ctype}"
        time.sleep(min(60, 10 * (i + 1)))  # Overpass asks clients to back off when busy
    raise OsmError(f"overpass {kind} failed after {attempts} attempts: {last}")


def fetch_all(slug: str, bbox: tuple[float, float, float, float], routing_bbox: tuple[float, float, float, float],
              event_date: date, cache_dir: Path) -> dict[str, Path]:
    """Cache one GeoJSON per layer. Snapshot is the day before the event. Roads and hospitals use the buffered box."""
    snap = event_date - timedelta(days=1)
    cache_dir.mkdir(parents=True, exist_ok=True)
    out: dict[str, Path] = {}
    for kind in QUERIES:
        p = cache_dir / f"osm_{kind}.json"
        if not p.exists():
            box = routing_bbox if kind in ("roads", "hospitals") else bbox
            feats = fetch_layer(kind, box, snap)
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps({"type": "FeatureCollection", "snapshot": snap.isoformat(), "source": "overpass",
                                       "features": feats}), encoding="utf-8")
            tmp.replace(p)  # never leave a half-written cache file
        out[kind] = p
    return out


_NOT_EMERGENCY = re.compile(r"veterin|animal|pashu|\bvet\b|\bpets?\b|dental|dentist|\bteeth\b", re.I)


def is_human_health_facility(tags: dict[str, Any]) -> bool:
    """False for animal hospitals and dental clinics, which OSM also tags amenity=hospital or clinic. A stretcher cannot be taken there."""
    if str(tags.get("amenity", "")).lower() in {"veterinary", "dentist"}:
        return False
    for key in ("healthcare", "healthcare:speciality", "speciality"):
        if _NOT_EMERGENCY.search(str(tags.get(key, ""))):
            return False
    return not _NOT_EMERGENCY.search(" ".join(str(tags.get(k, "")) for k in ("name", "name:en", "operator")))
