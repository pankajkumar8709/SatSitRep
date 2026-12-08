"""Mapping Agent: SAR change detection, terrain gates, vectorize, write flood_extent."""
from __future__ import annotations

import numpy as np
import rasterio
from sqlalchemy import text

from app.agents.common import EventRow, StepError
from app.db.session import admin_engine
from app.pipeline import flood
from app.pipeline.config import CFG
from app.pipeline.grid import make_grid


def _read(path):
    with rasterio.open(path) as ds:
        return ds.read().astype("float32")


def build_inputs(ev: EventRow) -> flood.Inputs:
    """Read the cached radar scenes and terrain for one event and prepare the model inputs (10 m grid)."""
    pre, post = _read(ev.cache / "s1_pre.tif"), _read(ev.cache / "s1_post.tif")
    z = np.load(ev.cache / "terrain.npz")
    bands = {}
    finite = np.ones(pre.shape[1:], bool)
    for name, arr in (("pre_vv", pre[0]), ("pre_vh", pre[1]), ("post_vv", post[0]), ("post_vh", post[1])):
        bands[name], ok = flood.prepare_band(arr, CFG.median_px)
        finite &= ok
    valid = (np.nan_to_num(pre[4]) > 0) & (np.nan_to_num(post[4]) > 0) & finite
    shadow = np.maximum(np.nan_to_num(pre[3]), np.nan_to_num(post[3]))  # same orbit, but take either date's flag
    return flood.Inputs(**bands, slope=z["slope"], hand=z["hand"], lia=np.nan_to_num(post[2], nan=0.0),
                        shadow=shadow, valid=valid)


def map_flood(ev: EventRow) -> str:
    grid = make_grid(ev.bbox)
    i = build_inputs(ev)
    g = flood.run_gates(i)
    classes = flood.classify(g.mask, g, i)
    polys = flood.vectorize(classes, grid.transform)
    if not polys:
        raise StepError("NO_FLOOD_FOUND", "no flood polygons after terrain gates")
    with admin_engine().begin() as c:
        c.execute(text("DELETE FROM flood_extent WHERE event_id=:e AND kind='flood'"), {"e": ev.id})
        for p in polys:
            c.execute(text("INSERT INTO flood_extent (event_id, kind, confidence, area_km2, method, geom) "
                           "VALUES (:e,'flood',:c,:a,'baseline', ST_Multi(ST_SetSRID(ST_GeomFromText(:w),4326)))"),
                      {"e": ev.id, "c": p["confidence"], "a": p["area_km2"], "w": p["geom"].wkt})
    return ", ".join(f"{p['confidence']} {p['area_km2']:.2f} km2" for p in polys)