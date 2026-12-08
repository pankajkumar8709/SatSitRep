"""Sentinel-2 L2A access through the free CDSE STAC and Process API (trd.md sections 4, 5.4, 5.7).

Scene choice is pure logic (`pick_post`, `pick_pre`) so it can be tested without the network."""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import requests

from app.pipeline.config import CFG, PipelineConfig
from app.pipeline.download import PROCESS_URL, DownloadError, token
from app.pipeline.grid import Grid
from app.pipeline.scenes import STAC_URL

EVALSCRIPT_S2 = """//VERSION=3
function setup() {
  return { input: [{ bands: ["B03", "B04", "B08", "B11", "SCL", "dataMask"] }],
           output: { bands: 6, sampleType: "FLOAT32" } };
}
function evaluatePixel(s) { return [s.B03, s.B04, s.B08, s.B11, s.SCL, s.dataMask]; }
"""
BANDS = ("B03", "B04", "B08", "B11", "SCL", "dataMask")


class NoOpticalError(RuntimeError):
    """No cloud-free Sentinel-2 scene in the window. Optional steps turn this into a plain 'skipped' message."""
    code = "NO_CLEAR_OPTICAL"


@dataclass(frozen=True)
class S2Day:
    day: date
    cloud: float          # mean eo:cloud_cover of the tiles seen that day, percent
    products: tuple[str, ...]


def group_days(items: list[dict[str, Any]]) -> list[S2Day]:
    """items: dicts with id, day (date), cloud (float or None). One entry per UTC day; unknown cloud counts as 100."""
    by: dict[date, list[dict[str, Any]]] = {}
    for it in items:
        by.setdefault(it["day"], []).append(it)
    out = []
    for d, its in by.items():
        clouds = [100.0 if i.get("cloud") is None else float(i["cloud"]) for i in its]
        out.append(S2Day(d, sum(clouds) / len(clouds), tuple(sorted(i["id"] for i in its))))
    return sorted(out, key=lambda s: s.day)


def rank_post(days: list[S2Day], event_date: date, sar_post: date, cfg: PipelineConfig = CFG) -> list[S2Day]:
    """Candidate scenes on or after the event, closest in time to the SAR post date first (ties: lower cloud cover).

    Tile-level cloud cover is only a pre-filter (up to s2_candidate_cloud_pct). The caller measures the clear fraction over the
    event bbox from the scene classification and applies the real limit."""
    ok = [d for d in days if d.day >= event_date and d.cloud <= cfg.s2_candidate_cloud_pct]
    if not ok:
        best = min((d.cloud for d in days if d.day >= event_date), default=None)
        why = "no Sentinel-2 scene after the event" if best is None else f"lowest tile cloud cover after the event is {best:.0f}%"
        raise NoOpticalError(f"no usable Sentinel-2 scene after the event ({why})")
    return sorted(ok, key=lambda d: (abs((d.day - sar_post).days), d.cloud))[:cfg.s2_max_tries]


def rank_pre(days: list[S2Day], event_date: date, cfg: PipelineConfig = CFG) -> list[S2Day]:
    """Candidate scenes before the event, latest first."""
    ok = [d for d in days if d.day < event_date and d.cloud <= cfg.s2_candidate_cloud_pct]
    if not ok:
        best = min((d.cloud for d in days if d.day < event_date), default=None)
        why = "no Sentinel-2 scene before the event" if best is None else f"lowest tile cloud cover before the event is {best:.0f}%"
        raise NoOpticalError(f"no usable pre-event Sentinel-2 scene ({why})")
    return sorted(ok, key=lambda d: (-d.day.toordinal(), d.cloud))[:cfg.s2_max_tries]


def search_days(bbox: tuple[float, float, float, float], start: date, end: date, retries: int = 6) -> list[S2Day]:
    """Sentinel-2 L2A scenes over the bbox between two dates (inclusive), grouped by day. Retries the STAC rate limit."""
    from pystac_client import Client
    from pystac_client.exceptions import APIError

    last: Exception | None = None
    for attempt in range(retries):
        try:
            cl = Client.open(STAC_URL)
            s = cl.search(collections=["sentinel-2-l2a"], bbox=bbox, datetime=f"{start.isoformat()}T00:00:00Z/{end.isoformat()}T23:59:59Z",
                          max_items=300)
            items = [{"id": it.id, "day": it.datetime.astimezone(timezone.utc).date(), "cloud": it.properties.get("eo:cloud_cover")}
                     for it in s.items()]
            return group_days(items)
        except (APIError, requests.RequestException) as e:  # 429 from the CDSE WAF is common; back off and retry
            last = e
            time.sleep(5 * (attempt + 1))
    raise DownloadError(f"Sentinel-2 catalogue search failed: {str(last)[:160]}", retryable=True)


def _request_tile(tok: str, bbox: tuple[float, float, float, float], w: int, h: int, day: date) -> np.ndarray:
    from rasterio.io import MemoryFile

    start = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
    body = {
        "input": {
            "bounds": {"bbox": list(bbox), "properties": {"crs": "http://www.opengis.net/def/crs/EPSG/0/4326"}},
            "data": [{"type": "sentinel-2-l2a",
                      "dataFilter": {"timeRange": {"from": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                                   "to": (start + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")},
                                     "mosaickingOrder": "leastCC"}}],
        },
        "output": {"width": w, "height": h, "responses": [{"identifier": "default", "format": {"type": "image/tiff"}}]},
        "evalscript": EVALSCRIPT_S2,
    }
    r = requests.post(PROCESS_URL, json=body, headers={"Authorization": f"Bearer {tok}"}, timeout=300)
    if r.status_code != 200:
        raise DownloadError(f"process api {r.status_code}: {r.text[:200]}", retryable=r.status_code >= 500 or r.status_code == 429)
    with MemoryFile(r.content) as mf, mf.open() as ds:
        return ds.read().astype("float32")


def download_s2(grid: Grid, day: date, out: Path, cfg: PipelineConfig = CFG) -> Path:
    """Six bands (B03, B04, B08, B11, SCL, dataMask) on a 20 m grid, tiled, mosaicked, cached as a GeoTIFF."""
    import rasterio

    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    tok = token()
    mosaic = np.zeros((6, grid.height, grid.width), np.float32)
    t = cfg.tile_px
    for y0 in range(0, grid.height, t):
        for x0 in range(0, grid.width, t):
            w, h = min(t, grid.width - x0), min(t, grid.height - y0)
            bbox = (grid.minx + x0 * grid.dx, grid.maxy - (y0 + h) * grid.dy, grid.minx + (x0 + w) * grid.dx, grid.maxy - y0 * grid.dy)
            mosaic[:, y0:y0 + h, x0:x0 + w] = _request_tile(tok, bbox, w, h, day)
    tmp = out.with_suffix(".tmp")
    profile = {"driver": "GTiff", "dtype": "float32", "count": 6, "height": grid.height, "width": grid.width,
               "crs": "EPSG:4326", "transform": grid.transform, "compress": "deflate", "predictor": 3}
    with rasterio.open(tmp, "w", driver="GTiff", **{k: v for k, v in profile.items() if k != "driver"}) as dst:
        dst.write(mosaic)
        dst.descriptions = BANDS
    tmp.replace(out)
    return out


def read_s2(path: Path) -> dict[str, np.ndarray]:
    import rasterio

    with rasterio.open(path) as ds:
        a = ds.read().astype("float32")
    return dict(zip(BANDS, a, strict=True))
