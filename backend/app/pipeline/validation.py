"""Validation against an independent optical water mask, and optical debris candidates (trd.md 5.4, 5.7).

Everything here is a pure function over numpy arrays on one common 20 m grid, so it is unit tested with synthetic data.
The optical mask is a reference only. It is never an input to the flood model."""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import numpy as np
from scipy import ndimage as ndi

from app.pipeline import flood
from app.pipeline.config import CFG, PipelineConfig
from app.pipeline.notes import split_note  # noqa: F401  (re-exported; the API imports it from notes without numpy)


def ndwi(b3: np.ndarray, b8: np.ndarray) -> np.ndarray:
    den = b3 + b8
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(den > 0, (b3 - b8) / den, np.nan)
    return out.astype(np.float32)


def ndvi(b4: np.ndarray, b8: np.ndarray) -> np.ndarray:
    den = b8 + b4
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(den > 0, (b8 - b4) / den, np.nan)
    return out.astype(np.float32)


def optical_valid(scl: np.ndarray, data_mask: np.ndarray, cfg: PipelineConfig = CFG) -> np.ndarray:
    """Pixels with data that the scene classification calls land or water (no cloud, shadow, snow, saturated, no data)."""
    return (np.nan_to_num(data_mask) > 0) & np.isin(np.nan_to_num(scl).astype(int), cfg.scl_valid)


def reference_water(b3: np.ndarray, b8: np.ndarray, valid: np.ndarray, slope: np.ndarray, hand: np.ndarray,
                    permanent: np.ndarray, cfg: PipelineConfig = CFG) -> np.ndarray:
    """NDWI above the threshold, inside the same physical gates as the radar model, minus permanent water.

    Permanent water (dark before the event in both radar polarisations) is removed so both masks describe new water."""
    w = ndwi(b3, b8) > cfg.ndwi_water
    return w & valid & (slope <= cfg.max_slope_deg) & (hand <= cfg.max_hand_m) & ~permanent


def drop_specks(mask: np.ndarray, min_px: int = 3) -> np.ndarray:
    """Remove connected groups smaller than min_px pixels (single-pixel NDWI noise). A 3x3 opening is not used: at 20 m it
    erases real rivers and flood channels that are only one to three pixels wide."""
    lab, n = ndi.label(mask)
    if n == 0:
        return mask
    sizes = ndi.sum(mask, lab, np.arange(1, n + 1))
    keep = np.concatenate([[False], sizes >= min_px])
    return keep[lab]


@dataclass(frozen=True)
class Metrics:
    iou: float | None
    precision: float | None
    recall: float | None
    f1: float | None
    tp: int
    fp: int
    fn: int


def _ratio(a: float, b: float) -> float | None:
    return None if b == 0 else float(a) / float(b)


def metrics(pred: np.ndarray, ref: np.ndarray, valid: np.ndarray) -> Metrics:
    """IoU, precision, recall and F1 over the valid pixels only. A ratio with an empty denominator is None, never 0."""
    p, r = pred & valid, ref & valid
    tp, fp, fn = int((p & r).sum()), int((p & ~r).sum()), int((~p & r).sum())
    return Metrics(_ratio(tp, tp + fp + fn), _ratio(tp, tp + fp), _ratio(tp, tp + fn), _ratio(2 * tp, 2 * tp + fp + fn), tp, fp, fn)


@dataclass(frozen=True)
class Failure:
    kind: str                 # false_negative (reference water we missed) or false_positive (flood the optical image does not show)
    cause: str                # code, see CAUSES
    pixels: int
    mask: np.ndarray          # the single connected component


CAUSES = ("cloud_edge", "radar_shadow", "terrain_gate", "no_sar_drop", "sar_only", "other")


def _near(mask: np.ndarray, px: int) -> np.ndarray:
    return ndi.binary_dilation(mask, iterations=px) if px > 0 and mask.any() else mask


def failure_case(pred: np.ndarray, ref: np.ndarray, valid: np.ndarray, *, optical_invalid: np.ndarray, radar_invalid: np.ndarray,
                 gate_removed: np.ndarray, sar_dropped: np.ndarray, edge_px: int = 2) -> Failure | None:
    """The largest false-positive or false-negative connected area and the most likely cause.

    optical_invalid: cloud, shadow, snow or no data in the optical scene.
    radar_invalid:   radar shadow, layover or no data.
    gate_removed:    radar water candidates removed by the slope or HAND gate.
    sar_dropped:     pixels where backscatter fell by more than the change threshold (a radar change signal exists)."""
    fn_mask, fp_mask = ref & valid & ~pred, pred & valid & ~ref
    best: tuple[str, np.ndarray, int] | None = None
    for kind, m in (("false_negative", fn_mask), ("false_positive", fp_mask)):
        lab, n = ndi.label(m)
        if n == 0:
            continue
        sizes = ndi.sum(m, lab, np.arange(1, n + 1))
        k = int(np.argmax(sizes)) + 1
        size = int(sizes[k - 1])
        if best is None or size > best[2]:
            best = (kind, lab == k, size)
    if best is None:
        return None
    kind, comp, size = best
    near_cloud, near_radar, near_gate = _near(optical_invalid, edge_px), _near(radar_invalid, edge_px), _near(gate_removed, edge_px)

    def mostly(m: np.ndarray) -> bool:
        return float((comp & m).sum()) / size >= 0.5

    if kind == "false_positive":
        cause = "cloud_edge" if mostly(near_cloud) else "sar_only"
    elif mostly(near_radar):
        cause = "radar_shadow"
    elif mostly(near_gate):
        cause = "terrain_gate"
    elif not mostly(sar_dropped):
        cause = "no_sar_drop"
    else:
        cause = "other"
    return Failure(kind, cause, size, comp)


CAUSE_TEXT = {
    "cloud_edge": "it sits next to cloud or cloud shadow in the optical image",
    "radar_shadow": "it lies in or beside radar shadow or layover, where the radar cannot see water",
    "terrain_gate": "it lies beside the slope or height-above-drainage limit that removes steep and high ground",
    "no_sar_drop": "the radar backscatter did not fall there (for example water covered by vegetation or a sandbar)",
    "sar_only": "the radar is dark there but the optical image shows no water (for example wet sediment or debris)",
    "other": "no single cause stands out",
}


def failure_note(f: Failure | None, pixel_m: float, gap_days: int) -> str:
    """Plain English text stored with the validation run. The cause code is a prefix so the UI can translate it."""
    gap = ("The optical image is from the same day as the radar pass. " if gap_days == 0 else
           f"The optical image was taken {abs(gap_days)} day{'s' if abs(gap_days) != 1 else ''} {'after' if gap_days > 0 else 'before'} the radar pass, "
           "so water may have moved or receded. ")
    if f is None:
        return f"[none] {gap}No false-positive or false-negative area was found."
    ha = f.pixels * pixel_m * pixel_m / 10_000.0
    what = ("Largest miss: the optical image shows water that the radar baseline did not flag" if f.kind == "false_negative" else
            "Largest false alarm: the radar baseline flags flood that the optical image does not show")
    return f"[{f.cause}] {gap}{what} ({ha:.1f} ha). Likely cause: {CAUSE_TEXT[f.cause]}."


@dataclass(frozen=True)
class Debris:
    mask: np.ndarray
    labels: np.ndarray
    confidence: dict[int, str]   # component label -> 'medium' or 'low'


def debris_candidates(pre: dict[str, np.ndarray], post: dict[str, np.ndarray], slope: np.ndarray, cfg: PipelineConfig = CFG) -> Debris:
    """Steep ground where vegetation vanished and shortwave infrared reflectance rose (trd.md 5.4).

    Needs a valid pixel in both scenes. Confidence is never above medium, and these areas are never counted in the headline figures."""
    valid = optical_valid(pre["SCL"], pre["dataMask"], cfg) & optical_valid(post["SCL"], post["dataMask"], cfg)
    d_ndvi = ndvi(post["B04"], post["B08"]) - ndvi(pre["B04"], pre["B08"])
    d_b11 = post["B11"] - pre["B11"]
    raw = valid & (slope >= cfg.debris_min_slope_deg) & (d_ndvi < -cfg.debris_ndvi_drop) & (d_b11 > cfg.debris_b11_rise)
    px20 = replace(cfg, pixel_m=cfg.s2_pixel_m, min_blob_ha=cfg.debris_min_ha)
    mask = flood.cleanup(np.nan_to_num(raw).astype(bool), px20)
    lab, n = ndi.label(mask)
    conf: dict[int, str] = {}
    if n:
        idx = np.arange(1, n + 1)
        area_ha = ndi.sum(mask, lab, idx) * cfg.s2_pixel_m ** 2 / 10_000.0
        mean_d = ndi.mean(np.nan_to_num(d_ndvi), lab, idx)
        for k in range(n):
            medium = area_ha[k] >= cfg.debris_medium_ha and mean_d[k] < -cfg.debris_medium_ndvi_drop
            conf[k + 1] = "medium" if medium else "low"
    return Debris(mask, lab, conf)


def mask_to_multipolygon(mask: np.ndarray, transform: Any, simplify_deg: float) -> tuple[Any, float] | None:
    """Polygonize a boolean mask. Returns (shapely MultiPolygon, area in km2 on the WGS84 ellipsoid) or None when empty."""
    from pyproj import Geod
    from rasterio.features import shapes
    from shapely.geometry import MultiPolygon, shape
    from shapely.ops import unary_union

    m = mask.astype(np.uint8)
    if not m.any():
        return None
    polys = [shape(g) for g, v in shapes(m, mask=mask, transform=transform) if v == 1]
    geom = unary_union(polys).simplify(simplify_deg, preserve_topology=True)
    if geom.is_empty:
        return None
    mp = geom if isinstance(geom, MultiPolygon) else MultiPolygon([geom]) if geom.geom_type == "Polygon" else MultiPolygon(
        [g for g in geom.geoms if g.geom_type == "Polygon"])
    geod = Geod(ellps="WGS84")
    return mp, round(sum(abs(geod.geometry_area_perimeter(p)[0]) for p in mp.geoms) / 1e6, 4)
