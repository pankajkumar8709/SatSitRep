"""Single source of truth for pipeline thresholds (trd.md section 5). Tune only here, log in DECISIONS.md."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class PipelineConfig:
    # scene selection
    max_post_gap_days: int = 12
    repeat_days: int = 12
    max_k: int = 3
    pair_tolerance_days: float = 0.25
    # flood baseline (dB)
    vh_water_db: float = -18.0
    vv_water_db: float = -15.0
    drop_db: float = -3.0
    # terrain gates
    max_slope_deg: float = 10.0
    max_hand_m: float = 15.0
    lia_min: float = 20.0
    lia_max: float = 70.0
    # cleanup (pixel size 10 m => 1 px = 0.01 ha)
    pixel_m: float = 10.0
    min_blob_ha: float = 0.5
    max_hole_ha: float = 0.2
    low_conf_blob_ha: float = 1.0
    gate_edge_px: int = 2
    gate_edge_frac: float = 0.5
    high_drop_db: float = -5.0
    high_hand_m: float = 8.0
    high_slope_deg: float = 5.0
    simplify_deg: float = 0.00005
    median_px: int = 5
    # impact
    road_buffer_m: float = 10.0
    snap_m: float = 500.0
    delayed_factor: float = 2.0
    building_radius_m: float = 500.0
    routing_buffer_km: float = 15.0
    speeds_kph: dict[str, float] = field(default_factory=lambda: {
        "motorway": 50, "trunk": 45, "primary": 40, "secondary": 30, "tertiary": 25,
        "unclassified": 20, "residential": 20, "service": 15, "track": 10,
    })
    # raster
    tile_px: int = 2000
    dem_factor: int = 3  # DEM and HAND are computed at 30 m (3 x 10 m)
    hand_channel_cells: int = 1000
    # optical (Sentinel-2) validation and debris, 20 m grid (trd.md 5.4, 5.7)
    s2_pixel_m: float = 20.0
    s2_max_cloud_pct: float = 30.0     # trd.md rule, applied to the clear fraction measured over the bbox
    s2_candidate_cloud_pct: float = 60.0  # tile-level cloud cover is only a pre-filter: a tile can be cloudy elsewhere
    s2_min_clear_frac: float = 0.5
    s2_max_tries: int = 3
    s2_post_window_days: int = 30      # search after the SAR post date
    s2_pre_window_days: int = 60       # search before the event date
    ndwi_water: float = 0.1
    scl_valid: tuple[int, ...] = (4, 5, 6, 7)   # vegetation, bare soil, water, unclassified
    debris_min_slope_deg: float = 15.0
    debris_ndvi_drop: float = 0.3
    debris_b11_rise: float = 0.02      # reflectance units; trd.md only says "rises"
    debris_min_ha: float = 0.5
    debris_medium_ha: float = 1.0
    debris_medium_ndvi_drop: float = 0.45


CFG = PipelineConfig()