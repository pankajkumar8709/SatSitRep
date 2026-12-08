"""Optical Agent: independent validation of the flood map and Sentinel-2 debris candidates (both optional, trd.md 5.4, 5.7).

Both steps skip, with a plain message, when no cloud-free Sentinel-2 scene exists. A skip never fails a run."""
from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

import numpy as np
from sqlalchemy import text

from app.agents import mapping_agent
from app.agents.common import EventRow, StepError
from app.db.session import admin_engine
from app.pipeline import flood, optical
from app.pipeline import validation as val
from app.pipeline.config import CFG
from app.pipeline.download import DownloadError
from app.pipeline.grid import Grid, make_grid


class Skipped(Exception):
    """Raised for an expected, explainable skip. The orchestrator logs it as ok with a 'skipped:' message."""


def _s1_post_day(ev: EventRow) -> date:
    with admin_engine().connect() as c:
        d = c.execute(text("SELECT acquired_at::date FROM scenes WHERE event_id=:e AND sensor='S1' AND role='post'"), {"e": ev.id}).scalar()
    if d is None:
        raise StepError("NO_SAME_ORBIT_PAIR", "run find_scenes first")
    return d


def _grid20(ev: EventRow) -> Grid:
    return make_grid(ev.bbox, CFG.s2_pixel_m)


def _set_scene(ev: EventRow, role: str, day: optical.S2Day, reason: str) -> None:
    with admin_engine().begin() as c:
        c.execute(text("DELETE FROM scenes WHERE event_id=:e AND sensor='S2' AND role=:r"), {"e": ev.id, "r": role})
        c.execute(text("INSERT INTO scenes (event_id, sensor, role, acquired_at, product_id, selection_reason) "
                       "VALUES (:e,'S2',:r,:t,:p,:why)"),
                  {"e": ev.id, "r": role, "t": f"{day.day.isoformat()}T00:00:00Z", "p": ",".join(day.products), "why": reason})


def _terrain20(ev: EventRow, grid: Grid) -> tuple[np.ndarray, np.ndarray]:
    z = np.load(ev.cache / "terrain.npz")
    slope, hand = z["slope"][::2, ::2], z["hand"][::2, ::2]
    if slope.shape != (grid.height, grid.width):
        raise StepError("STEP_FAILED", f"terrain grid {slope.shape} does not match the 20 m grid {(grid.height, grid.width)}")
    return slope, hand


def _fetch(ev: EventRow, grid: Grid, day: optical.S2Day, tag: str) -> dict[str, np.ndarray]:
    try:
        path = optical.download_s2(grid, day.day, ev.cache / f"s2_{tag}_{day.day.isoformat()}.tif")
    except DownloadError as e:
        raise StepError("DOWNLOAD_FAILED", str(e), retryable=e.retryable) from e
    return optical.read_s2(path)


def _ranked_post(ev: EventRow) -> tuple[list[optical.S2Day], date]:
    sar_post = _s1_post_day(ev)
    try:
        days = optical.search_days(ev.bbox, ev.event_date, sar_post + timedelta(days=CFG.s2_post_window_days))
        return optical.rank_post(days, ev.event_date, sar_post), sar_post
    except optical.NoOpticalError as e:
        raise Skipped(str(e)) from e
    except DownloadError as e:
        raise StepError("DOWNLOAD_FAILED", str(e), retryable=e.retryable) from e


def _first_clear(ev: EventRow, grid: Grid, ranked: list[optical.S2Day], tag: str) -> tuple[optical.S2Day, dict[str, np.ndarray], float]:
    """Download candidates in order and keep the first whose clear fraction over the event bbox is high enough."""
    seen: list[str] = []
    for day in ranked:
        bands = _fetch(ev, grid, day, tag)
        clear = float(val.optical_valid(bands["SCL"], bands["dataMask"]).mean())
        if clear >= CFG.s2_min_clear_frac:
            return day, bands, clear
        seen.append(f"{day.day} {clear:.0%}")
    raise Skipped("no Sentinel-2 scene is clear enough over the event area (clear share: " + ", ".join(seen) +
                  f"; need {CFG.s2_min_clear_frac:.0%})")


def _rasterize(ev: EventRow, grid: Grid) -> np.ndarray:
    """Flood polygons (high and medium confidence, the headline definition) on the 20 m grid."""
    import json

    from rasterio.features import rasterize
    from shapely.geometry import shape

    with admin_engine().connect() as c:
        rows = c.execute(text("SELECT ST_AsGeoJSON(geom) FROM flood_extent WHERE event_id=:e AND kind='flood' "
                              "AND confidence IN ('high','medium')"), {"e": ev.id}).all()
    shapes = [(shape(json.loads(r[0])), 1) for r in rows]
    if not shapes:
        raise Skipped("no high or medium confidence flood polygons to compare")
    return rasterize(shapes, out_shape=(grid.height, grid.width), transform=grid.transform, fill=0, dtype="uint8").astype(bool)


def validate(ev: EventRow) -> str:
    try:
        return _validate(ev)
    except Skipped as e:
        with admin_engine().begin() as c:
            c.execute(text("DELETE FROM validation_runs WHERE event_id=:e"), {"e": ev.id})
            c.execute(text("DELETE FROM scenes WHERE event_id=:e AND sensor='S2' AND role='post'"), {"e": ev.id})
        return f"skipped: {e}"


def _validate(ev: EventRow) -> str:
    ranked, sar_post = _ranked_post(ev)
    grid = _grid20(ev)
    day, s2, _clear = _first_clear(ev, grid, ranked, "post")
    slope, hand = _terrain20(ev, grid)

    i10 = mapping_agent.build_inputs(ev)                       # radar, 10 m
    g = flood.run_gates(i10)
    sub = (slice(None, None, 2), slice(None, None, 2))
    permanent, s1_valid = g.permanent[sub], i10.valid[sub]
    radar_invalid = (~i10.valid | (i10.shadow == 1) | (i10.lia < CFG.lia_min) | (i10.lia > CFG.lia_max))[sub]
    gate_removed, sar_dropped = g.removed_by_gates[sub], (g.d_vh < CFG.drop_db)[sub]
    del i10, g

    s2_ok = val.optical_valid(s2["SCL"], s2["dataMask"])
    valid = s2_ok & s1_valid
    if valid.mean() < 0.25:
        raise Skipped(f"only {valid.mean():.0%} of the area is clear in both the radar and the optical scene")
    ref = val.reference_water(s2["B03"], s2["B08"], valid, slope, hand, permanent)
    ref = val.drop_specks(ref)
    if not (ref & valid).any():
        raise Skipped("the optical image shows no new water in the clear area, so there is nothing to compare")
    pred = _rasterize(ev, grid)
    m = val.metrics(pred, ref, valid)
    f = val.failure_case(pred, ref, valid, optical_invalid=~s2_ok, radar_invalid=radar_invalid, gate_removed=gate_removed,
                         sar_dropped=sar_dropped)
    gap = (day.day - sar_post).days
    note = val.failure_note(f, CFG.s2_pixel_m, gap)

    ref_poly = val.mask_to_multipolygon(ref & valid, grid.transform, 0.0001)
    fail_poly = val.mask_to_multipolygon(f.mask, grid.transform, 0.0001) if f is not None else None
    name = f"Optical water mask (Sentinel-2, independent sensor, {day.cloud:.0f}% cloud)"
    _set_scene(ev, "post", day, "validation_reference")
    with admin_engine().begin() as c:
        c.execute(text("DELETE FROM validation_runs WHERE event_id=:e"), {"e": ev.id})
        c.execute(text(
            "INSERT INTO validation_runs (event_id, reference_name, reference_date, iou, precision, recall, f1, failure_note, reference_geom, failure_geom) "
            "VALUES (:e,:n,:d,:iou,:p,:r,:f1,:note, ST_Multi(ST_GeomFromText(CAST(:rg AS text),4326)), CASE WHEN CAST(:fg AS text) IS NULL THEN NULL ELSE ST_Multi(ST_GeomFromText(CAST(:fg AS text),4326)) END)"),
            {"e": ev.id, "n": name, "d": day.day, "iou": _r(m.iou), "p": _r(m.precision), "r": _r(m.recall), "f1": _r(m.f1), "note": note,
             "rg": ref_poly[0].wkt if ref_poly else None, "fg": fail_poly[0].wkt if fail_poly else None})
    return (f"S2 {day.day} ({gap:+d} d vs radar, {day.cloud:.0f}% cloud): IoU {_fmt(m.iou)}, F1 {_fmt(m.f1)}, "
            f"precision {_fmt(m.precision)}, recall {_fmt(m.recall)}; clear area {valid.mean():.0%}")


def _r(x: float | None) -> float | None:
    return None if x is None else round(x, 4)


def _fmt(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.2f}"


def debris(ev: EventRow) -> str:
    try:
        return _debris(ev)
    except Skipped as e:
        with admin_engine().begin() as c:
            c.execute(text("DELETE FROM flood_extent WHERE event_id=:e AND kind='debris_candidate'"), {"e": ev.id})
            c.execute(text("DELETE FROM scenes WHERE event_id=:e AND sensor='S2' AND role='pre'"), {"e": ev.id})
        return f"skipped: {e}"


def _debris(ev: EventRow) -> str:
    ranked_post, _sar = _ranked_post(ev)
    try:
        days = optical.search_days(ev.bbox, ev.event_date - timedelta(days=CFG.s2_pre_window_days), ev.event_date - timedelta(days=1))
        ranked_pre = optical.rank_pre(days, ev.event_date)
    except optical.NoOpticalError as e:
        raise Skipped(str(e)) from e
    except DownloadError as e:
        raise StepError("DOWNLOAD_FAILED", str(e), retryable=e.retryable) from e
    grid = _grid20(ev)
    post_day, post, _c1 = _first_clear(ev, grid, ranked_post, "post")
    pre_day, pre, _c2 = _first_clear(ev, grid, ranked_pre, "pre")
    slope, _hand = _terrain20(ev, grid)
    d = val.debris_candidates(pre, post, slope)
    _set_scene(ev, "pre", pre_day, "debris_pre")
    _set_scene(ev, "post", post_day, "optical_post")
    px_cfg = replace(CFG, pixel_m=CFG.s2_pixel_m)
    rows = []
    for conf in ("medium", "low"):
        labels = [k for k, c in d.confidence.items() if c == conf]
        if not labels:
            continue
        poly = val.mask_to_multipolygon(np.isin(d.labels, labels), grid.transform, px_cfg.simplify_deg)
        if poly:
            rows.append((conf, poly))
    with admin_engine().begin() as c:
        c.execute(text("DELETE FROM flood_extent WHERE event_id=:e AND kind='debris_candidate'"), {"e": ev.id})
        for conf, (mp, km2) in rows:
            c.execute(text("INSERT INTO flood_extent (event_id, kind, confidence, area_km2, method, geom) "
                           "VALUES (:e,'debris_candidate',:c,:a,'baseline', ST_Multi(ST_SetSRID(ST_GeomFromText(:w),4326)))"),
                      {"e": ev.id, "c": conf, "a": km2, "w": mp.wkt})
    if not rows:
        return f"no debris candidates (S2 pre {pre_day.day}, post {post_day.day})"
    return f"S2 pre {pre_day.day}, post {post_day.day}: " + ", ".join(f"{conf} {km2:.2f} km2" for conf, (_, km2) in rows)
