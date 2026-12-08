"""Copernicus GLO-30 from the public AWS bucket, then slope and HAND on a 30 m grid (trd.md 5.2)."""
from __future__ import annotations

import math
import tempfile
from pathlib import Path

import numpy as np

from app.pipeline.config import CFG
from app.pipeline.grid import Grid

BUCKET = "https://copernicus-dem-30m.s3.amazonaws.com"


def tile_url(lat: int, lon: int) -> str:
    ns = "N" if lat >= 0 else "S"
    ew = "E" if lon >= 0 else "W"
    name = f"Copernicus_DSM_COG_10_{ns}{abs(lat):02d}_00_{ew}{abs(lon):03d}_00_DEM"
    return f"/vsicurl/{BUCKET}/{name}/{name}.tif"


def read_dem(grid30: Grid) -> np.ndarray:
    import rasterio
    from rasterio.warp import Resampling, reproject

    minx, miny, maxx, maxy = grid30.bbox
    out = np.full((grid30.height, grid30.width), np.nan, np.float32)
    for lat in range(math.floor(miny), math.floor(maxy) + 1):
        for lon in range(math.floor(minx), math.floor(maxx) + 1):
            try:
                with rasterio.open(tile_url(lat, lon)) as src:
                    tmp = np.full(out.shape, np.nan, np.float32)
                    reproject(rasterio.band(src, 1), tmp, dst_transform=grid30.transform, dst_crs="EPSG:4326",
                              dst_nodata=np.nan, resampling=Resampling.bilinear)
                    out = np.where(np.isnan(out), tmp, out)
            except rasterio.errors.RasterioIOError:
                continue  # ocean or missing tile
    if np.isnan(out).all():
        raise RuntimeError("DEM tiles not reachable")
    return np.where(np.isnan(out), np.nanmedian(out), out)


def slope_deg(dem: np.ndarray, spacing_m: float = 30.0) -> np.ndarray:
    gy, gx = np.gradient(dem.astype("float64"), spacing_m)
    return np.degrees(np.arctan(np.hypot(gx, gy))).astype("float32")


def hand(dem: np.ndarray, grid30: Grid) -> np.ndarray:
    """Height above nearest drainage via pysheds. Channel = accumulation above CFG.hand_channel_cells."""
    import rasterio
    from pysheds.grid import Grid as PGrid

    with tempfile.TemporaryDirectory() as d:
        p = str(Path(d) / "dem.tif")
        with rasterio.open(p, "w", driver="GTiff", dtype="float32", count=1, height=dem.shape[0], width=dem.shape[1],
                           crs="EPSG:4326", transform=grid30.transform) as dst:
            dst.write(dem.astype("float32"), 1)
        g = PGrid.from_raster(p)
        raw = g.read_raster(p)
        filled = g.fill_pits(raw)
        filled = g.fill_depressions(filled)
        filled = g.resolve_flats(filled)
        fdir = g.flowdir(filled)
        acc = g.accumulation(fdir)
        h = g.compute_hand(fdir, filled, acc > CFG.hand_channel_cells)
        arr = np.array(h, dtype="float32")
    return np.where(np.isfinite(arr), arr, 999.0).astype("float32")


def upsample(a: np.ndarray, grid: Grid, f: int = CFG.dem_factor) -> np.ndarray:
    big = np.repeat(np.repeat(a, f, axis=0), f, axis=1)
    return big[: grid.height, : grid.width]


def terrain(grid: Grid, cache: Path) -> tuple[np.ndarray, np.ndarray]:
    """Return (slope_deg, hand_m) on the 10 m grid. Cached as compressed npz."""
    if cache.exists():
        z = np.load(cache)
        return z["slope"], z["hand"]
    g30 = grid.coarse(CFG.dem_factor)
    dem = read_dem(g30)
    s, h = upsample(slope_deg(dem), grid), upsample(hand(dem, g30), grid)
    cache.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(cache, slope=s, hand=h)
    return s, h