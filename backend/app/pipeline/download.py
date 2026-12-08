"""Sentinel-1 terrain-corrected download through the CDSE Sentinel Hub Process API (trd.md section 4).
Band names and options are confirmed in the Phase 1 spike; record the outcome in DECISIONS.md."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import requests

from app.pipeline.config import CFG
from app.pipeline.grid import Grid

TOKEN_URL = "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
PROCESS_URL = "https://sh.dataspace.copernicus.eu/api/v1/process"

EVALSCRIPT_S1 = """//VERSION=3
function setup() {
  return { input: [{ bands: ["VV", "VH", "localIncidenceAngle", "shadowMask", "dataMask"] }],
           output: { bands: 5, sampleType: "FLOAT32" } };
}
function evaluatePixel(s) { return [s.VV, s.VH, s.localIncidenceAngle, s.shadowMask, s.dataMask]; }
"""


class DownloadError(RuntimeError):
    code = "DOWNLOAD_FAILED"

    def __init__(self, message: str, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable


def token() -> str:
    cid, sec = os.environ.get("CDSE_CLIENT_ID", ""), os.environ.get("CDSE_CLIENT_SECRET", "")
    if not cid or not sec:
        raise DownloadError("CDSE_CLIENT_ID and CDSE_CLIENT_SECRET are not set", retryable=False)
    r = requests.post(TOKEN_URL, data={"grant_type": "client_credentials", "client_id": cid, "client_secret": sec}, timeout=30)
    if r.status_code != 200:
        raise DownloadError(f"token request failed: {r.status_code}", retryable=r.status_code >= 500 or r.status_code == 429)
    return r.json()["access_token"]


def _request_tile(tok: str, bbox: tuple[float, float, float, float], w: int, h: int, day: datetime, direction: str) -> np.ndarray:
    from rasterio.io import MemoryFile

    start = day.replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=timezone.utc)
    body = {
        "input": {
            "bounds": {"bbox": list(bbox), "properties": {"crs": "http://www.opengis.net/def/crs/EPSG/0/4326"}},
            "data": [{
                "type": "sentinel-1-grd",
                "dataFilter": {"timeRange": {"from": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                             "to": (start + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")},
                               "acquisitionMode": "IW", "polarization": "DV", "resolution": "HIGH",
                               "orbitDirection": direction.upper()},
                "processing": {"orthorectify": True, "demInstance": "COPERNICUS_30", "backCoeff": "GAMMA0_TERRAIN",
                               "speckleFilter": {"type": "NONE"}},
            }],
        },
        "output": {"width": w, "height": h, "responses": [{"identifier": "default", "format": {"type": "image/tiff"}}]},
        "evalscript": EVALSCRIPT_S1,
    }
    r = requests.post(PROCESS_URL, json=body, headers={"Authorization": f"Bearer {tok}"}, timeout=300)
    if r.status_code != 200:
        # 4xx other than 429 means the request itself is wrong; repeating it only spends quota
        raise DownloadError(f"process api {r.status_code}: {r.text[:200]}", retryable=r.status_code >= 500 or r.status_code == 429)
    with MemoryFile(r.content) as mf, mf.open() as ds:
        return ds.read().astype("float32")


def download_s1(grid: Grid, day: datetime, direction: str, out: Path) -> Path:
    """Tile the grid into <= tile_px squares, request each, mosaic, write a 5-band GeoTIFF (cached)."""
    import rasterio

    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    tok = token()
    mosaic = np.full((5, grid.height, grid.width), np.nan, np.float32)
    t = CFG.tile_px
    for y0 in range(0, grid.height, t):
        for x0 in range(0, grid.width, t):
            w, h = min(t, grid.width - x0), min(t, grid.height - y0)
            bbox = (grid.minx + x0 * grid.dx, grid.maxy - (y0 + h) * grid.dy, grid.minx + (x0 + w) * grid.dx, grid.maxy - y0 * grid.dy)
            mosaic[:, y0:y0 + h, x0:x0 + w] = _request_tile(tok, bbox, w, h, day, direction)
    profile = {"driver": "GTiff", "dtype": "float32", "count": 5, "height": grid.height, "width": grid.width,
               "crs": "EPSG:4326", "transform": grid.transform, "compress": "deflate", "nodata": np.nan}
    with rasterio.open(out, "w", **profile) as dst:
        dst.write(mosaic)
    return out