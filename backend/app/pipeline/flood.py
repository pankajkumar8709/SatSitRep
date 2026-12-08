"""Flood baseline: same-orbit change detection, terrain gates, cleanup, confidence (trd.md 5.3).
Arrays are numpy; all functions are pure so they are unit-testable with synthetic data."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy import ndimage as ndi

from app.pipeline.config import CFG, PipelineConfig


@dataclass
class Inputs:
    pre_vv: np.ndarray  # dB
    pre_vh: np.ndarray
    post_vv: np.ndarray
    post_vh: np.ndarray
    slope: np.ndarray  # degrees
    hand: np.ndarray  # metres
    lia: np.ndarray  # local incidence angle, degrees
    shadow: np.ndarray  # 1 where radar shadow
    valid: np.ndarray  # bool data mask


def to_db(lin: np.ndarray) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        db = 10.0 * np.log10(np.where(lin > 0, lin, np.nan))
    return np.clip(np.nan_to_num(db, nan=-35.0), -35.0, 5.0)


def speckle(db: np.ndarray, size: int) -> np.ndarray:
    return ndi.median_filter(db, size=size)


def prepare_band(lin: np.ndarray, size: int) -> tuple[np.ndarray, np.ndarray]:
    """Linear backscatter -> speckle-filtered dB, plus a finite mask.
    Missing pixels (NaN or inf, which terrain correction produces in radar shadow) are filled with the band median
    before filtering. Filling them with the dB floor instead would read as dark water and the median filter would
    spread that darkness into valid neighbours."""
    finite = np.isfinite(lin)
    if not finite.any():
        return np.full(lin.shape, -35.0, np.float32), finite
    filled = np.where(finite, lin, np.median(lin[finite]))
    return speckle(to_db(filled), size), finite


@dataclass
class Gated:
    candidate: np.ndarray
    permanent: np.ndarray
    removed_by_gates: np.ndarray
    mask: np.ndarray
    d_vh: np.ndarray


def candidate_mask(i: Inputs, cfg: PipelineConfig = CFG) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    d_vh = i.post_vh - i.pre_vh
    d_vv = i.post_vv - i.pre_vv
    cand = ((i.post_vh < cfg.vh_water_db) & (d_vh < cfg.drop_db)) | ((i.post_vv < cfg.vv_water_db) & (d_vv < cfg.drop_db))
    permanent = (i.pre_vh < cfg.vh_water_db) & (i.pre_vv < cfg.vv_water_db)
    return cand & ~permanent, permanent, d_vh


def terrain_gates(i: Inputs, cfg: PipelineConfig = CFG) -> np.ndarray:
    """True where a pixel passes every hard terrain rule."""
    return (
        (i.slope <= cfg.max_slope_deg)
        & (i.hand <= cfg.max_hand_m)
        & (i.shadow != 1)
        & (i.lia >= cfg.lia_min) & (i.lia <= cfg.lia_max)
        & i.valid
    )


def cleanup(mask: np.ndarray, cfg: PipelineConfig = CFG) -> np.ndarray:
    px_ha = (cfg.pixel_m * cfg.pixel_m) / 10_000.0
    m = ndi.binary_opening(mask, structure=np.ones((3, 3), bool))
    inv = ~m
    lab, n = ndi.label(inv)
    if n:
        sizes = ndi.sum(inv, lab, index=np.arange(1, n + 1))
        edge = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])).tolist())
        for idx, s in enumerate(sizes, start=1):
            if s * px_ha < cfg.max_hole_ha and idx not in edge:
                m[lab == idx] = True
    lab, n = ndi.label(m)
    if n:
        sizes = ndi.sum(m, lab, index=np.arange(1, n + 1))
        small = np.isin(lab, [i + 1 for i, s in enumerate(sizes) if s * px_ha < cfg.min_blob_ha])
        m = m & ~small
    return m


def run_gates(i: Inputs, cfg: PipelineConfig = CFG) -> Gated:
    cand, permanent, d_vh = candidate_mask(i, cfg)
    gates = terrain_gates(i, cfg)
    removed = cand & ~gates
    mask = cleanup(cand & gates, cfg)
    return Gated(cand, permanent, removed, mask, d_vh)


def classify(mask: np.ndarray, g: Gated, i: Inputs, cfg: PipelineConfig = CFG) -> np.ndarray:
    """Return int8 array: 0 none, 1 low, 2 medium, 3 high. One class per connected component."""
    out = np.zeros(mask.shape, np.int8)
    lab, n = ndi.label(mask)
    if n == 0:
        return out
    idx = np.arange(1, n + 1)
    area_px = ndi.sum(mask, lab, idx)
    mean_d = ndi.mean(g.d_vh, lab, idx)
    mean_h = ndi.mean(i.hand, lab, idx)
    mean_s = ndi.mean(i.slope, lab, idx)
    near_removed = ndi.binary_dilation(g.removed_by_gates, iterations=cfg.gate_edge_px)
    near_frac = ndi.mean(near_removed.astype(float), lab, idx)
    px_ha = (cfg.pixel_m * cfg.pixel_m) / 10_000.0
    for k in range(n):
        area_ha = area_px[k] * px_ha
        if area_ha < cfg.low_conf_blob_ha or near_frac[k] > cfg.gate_edge_frac:
            cls = 1
        elif mean_d[k] < cfg.high_drop_db and mean_h[k] < cfg.high_hand_m and mean_s[k] < cfg.high_slope_deg:
            cls = 3
        else:
            cls = 2
        out[lab == k + 1] = cls
    return out


CONF_NAMES = {1: "low", 2: "medium", 3: "high"}


def vectorize(classes: np.ndarray, transform: Any, cfg: PipelineConfig = CFG) -> list[dict[str, Any]]:
    """Polygonize each confidence class, dissolve, simplify. Returns dicts with confidence, area_km2, geom (shapely)."""
    from pyproj import Geod
    from rasterio.features import shapes
    from shapely.geometry import MultiPolygon, shape
    from shapely.ops import unary_union

    geod = Geod(ellps="WGS84")
    out: list[dict[str, Any]] = []
    for val, name in CONF_NAMES.items():
        m = (classes == val).astype(np.uint8)
        if not m.any():
            continue
        polys = [shape(g) for g, v in shapes(m, mask=m.astype(bool), transform=transform) if v == 1]
        geom = unary_union(polys).simplify(cfg.simplify_deg, preserve_topology=True)
        if geom.is_empty:
            continue
        mp = geom if isinstance(geom, MultiPolygon) else MultiPolygon([geom]) if geom.geom_type == "Polygon" else MultiPolygon(
            [g for g in geom.geoms if g.geom_type == "Polygon"])
        area_m2 = sum(abs(geod.geometry_area_perimeter(p)[0]) for p in mp.geoms)
        out.append({"confidence": name, "area_km2": round(area_m2 / 1e6, 4), "geom": mp})
    return out