from datetime import date

import numpy as np
import pytest

from app.pipeline import optical
from app.pipeline import validation as v
from app.pipeline.config import CFG


def _z(shape=(40, 40)):
    return np.zeros(shape, bool)


def test_ndwi_water_and_land():
    b3, b8 = np.array([[0.10, 0.05]], np.float32), np.array([[0.03, 0.30]], np.float32)
    n = v.ndwi(b3, b8)
    assert n[0, 0] > CFG.ndwi_water > n[0, 1]


def test_ndwi_zero_denominator_is_nan_not_water():
    n = v.ndwi(np.zeros((1, 1), np.float32), np.zeros((1, 1), np.float32))
    assert np.isnan(n[0, 0]) and not (n > CFG.ndwi_water)[0, 0]


def test_optical_valid_excludes_cloud_shadow_snow_and_nodata():
    scl = np.array([[4, 5, 6, 8, 9, 3, 11, 0]], np.float32)
    ok = v.optical_valid(scl, np.ones_like(scl))
    assert ok.tolist() == [[True, True, True, False, False, False, False, False]]
    assert not v.optical_valid(scl, np.zeros_like(scl)).any()


def test_reference_water_applies_gates_and_removes_permanent_water():
    n = (4, 4)
    b3, b8 = np.full(n, 0.2, np.float32), np.full(n, 0.05, np.float32)   # NDWI = 0.6 everywhere
    valid = np.ones(n, bool)
    slope, hand = np.full(n, 2.0, np.float32), np.full(n, 3.0, np.float32)
    slope[0, 0] = 25.0          # too steep
    hand[0, 1] = 40.0           # too high above drainage
    perm = _z(n)
    perm[0, 2] = True           # river that was already there
    valid[0, 3] = False         # cloud
    out = v.reference_water(b3, b8, valid, slope, hand, perm)
    assert out[0].tolist() == [False, False, False, False]
    assert out[1:].all()


def test_metrics_known_values():
    pred, ref, valid = _z(), _z(), np.ones((40, 40), bool)
    pred[:10, :10] = True       # 100 px
    ref[:10, 5:15] = True       # 100 px, overlap 50
    m = v.metrics(pred, ref, valid)
    assert (m.tp, m.fp, m.fn) == (50, 50, 50)
    assert m.iou == pytest.approx(50 / 150)
    assert m.precision == pytest.approx(0.5) and m.recall == pytest.approx(0.5) and m.f1 == pytest.approx(0.5)


def test_metrics_ignores_invalid_pixels_and_never_invents_zero():
    pred, ref, valid = _z(), _z(), _z()
    pred[:5, :5] = True
    ref[:5, :5] = True
    m = v.metrics(pred, ref, valid)                      # nothing is valid
    assert m.iou is None and m.f1 is None
    valid[:5, :2] = True
    assert v.metrics(pred, ref, valid).iou == 1.0


def _ctx(shape=(40, 40)):
    return {k: _z(shape) for k in ("optical_invalid", "radar_invalid", "gate_removed", "sar_dropped")}


def test_failure_picks_largest_area_and_cloud_cause():
    pred, ref, valid = _z(), _z(), np.ones((40, 40), bool)
    pred[2:4, 2:4] = True                                # small false positive (4 px)
    ref[20:30, 20:30] = True                             # large miss (100 px)
    c = _ctx()
    c["sar_dropped"][20:30, 20:30] = True
    f = v.failure_case(pred, ref, valid, **c)
    assert f.kind == "false_negative" and f.pixels == 100 and f.cause == "other"
    c["optical_invalid"][:] = False
    c["radar_invalid"][19:31, 19:31] = True
    assert v.failure_case(pred, ref, valid, **c).cause == "radar_shadow"
    c2 = _ctx()
    c2["gate_removed"][19:31, 19:31] = True
    assert v.failure_case(pred, ref, valid, **c2).cause == "terrain_gate"
    assert v.failure_case(pred, ref, valid, **_ctx()).cause == "no_sar_drop"


def test_failure_false_positive_causes():
    pred, ref, valid = _z(), _z(), np.ones((40, 40), bool)
    pred[10:20, 10:20] = True
    c = _ctx()
    f = v.failure_case(pred, ref, valid, **c)
    assert (f.kind, f.cause) == ("false_positive", "sar_only")
    c["optical_invalid"][9:21, 9:21] = True
    assert v.failure_case(pred, ref, valid, **c).cause == "cloud_edge"


def test_failure_none_when_masks_agree():
    m = _z()
    m[5:9, 5:9] = True
    assert v.failure_case(m, m, np.ones((40, 40), bool), **_ctx()) is None


def test_failure_note_has_code_gap_and_split():
    f = v.Failure("false_negative", "terrain_gate", 250, np.zeros((2, 2), bool))
    note = v.failure_note(f, 20.0, 19)
    code, text = v.split_note(note)
    assert code == "terrain_gate" and "19 days after" in text and "10.0 ha" in text
    assert v.split_note("plain") == (None, "plain")
    assert "same day" in v.failure_note(None, 20.0, 0)


def _scene(n=30, vegetated=True):
    return {"B03": np.full((n, n), 0.06, np.float32), "B04": np.full((n, n), 0.04, np.float32),
            "B08": np.full((n, n), 0.40 if vegetated else 0.10, np.float32), "B11": np.full((n, n), 0.15, np.float32),
            "SCL": np.full((n, n), 4, np.float32), "dataMask": np.ones((n, n), np.float32)}


def test_debris_needs_steep_ground_ndvi_drop_and_swir_rise():
    n = 30
    pre, post = _scene(n), _scene(n)
    post["B08"][5:25, 5:25] = 0.08           # vegetation gone
    post["B04"][5:25, 5:25] = 0.09
    post["B11"][5:25, 5:25] = 0.30           # SWIR up
    steep, flat = np.full((n, n), 30.0, np.float32), np.full((n, n), 3.0, np.float32)
    d = v.debris_candidates(pre, post, steep)
    assert d.mask[10, 10] and not d.mask[0, 0]
    assert set(d.confidence.values()) <= {"low", "medium"}      # never high
    assert not v.debris_candidates(pre, post, flat).mask.any()   # flat ground: that is crop change or water, not debris
    post2 = {k: a.copy() for k, a in post.items()}
    post2["B11"][:] = 0.15                                        # no SWIR rise
    assert not v.debris_candidates(pre, post2, steep).mask.any()
    post3 = {k: a.copy() for k, a in post.items()}
    post3["SCL"][:] = 9                                           # cloud in the post scene
    assert not v.debris_candidates(pre, post3, steep).mask.any()


def test_mask_to_polygon_area_roughly_matches():
    from rasterio.transform import from_origin

    m = np.zeros((50, 50), bool)
    m[10:30, 10:30] = True                                         # 20 x 20 px of 0.0002 deg
    out = v.mask_to_multipolygon(m, from_origin(88.0, 27.0, 0.0002, 0.0002), 0.00001)
    assert out is not None and 0.17 < out[1] < 0.19               # 0.004 deg square: about 444 m x 397 m at 27 N
    assert v.mask_to_multipolygon(np.zeros((5, 5), bool), from_origin(0, 0, 1, 1), 0.0) is None


def _days(*rows):
    return optical.group_days([{"id": f"p{i}", "day": date.fromisoformat(d), "cloud": c} for i, (d, c) in enumerate(rows)])


def test_group_days_merges_tiles_and_treats_unknown_cloud_as_cloudy():
    d = _days(("2023-10-26", 10.0), ("2023-10-26", 20.0), ("2023-10-31", None))
    assert [x.day.isoformat() for x in d] == ["2023-10-26", "2023-10-31"]
    assert d[0].cloud == 15.0 and d[1].cloud == 100.0


def test_rank_post_orders_by_closeness_to_radar_and_prefilters_cloud():
    d = _days(("2023-09-26", 5.0), ("2023-10-06", 80.0), ("2023-10-11", 20.0), ("2023-10-26", 11.0), ("2023-10-08", 55.0))
    got = optical.rank_post(d, date(2023, 10, 4), date(2023, 10, 7))
    assert [x.day.isoformat() for x in got] == ["2023-10-08", "2023-10-11", "2023-10-26"]      # before the event and 80% cloud dropped
    with pytest.raises(optical.NoOpticalError):
        optical.rank_post(_days(("2023-10-06", 80.0)), date(2023, 10, 4), date(2023, 10, 7))


def test_rank_pre_is_latest_first():
    d = _days(("2023-08-01", 5.0), ("2023-09-16", 25.0), ("2023-09-26", 60.0), ("2023-10-11", 5.0), ("2023-09-21", 90.0))
    assert [x.day.isoformat() for x in optical.rank_pre(d, date(2023, 10, 4))] == ["2023-09-26", "2023-09-16", "2023-08-01"]
    with pytest.raises(optical.NoOpticalError):
        optical.rank_pre(_days(("2023-10-11", 5.0)), date(2023, 10, 4))


def test_drop_specks_keeps_thin_rivers_but_removes_single_pixels():
    m = _z()
    m[5, 5] = True                       # single pixel of noise
    m[20, 2:30] = True                   # river one pixel wide and 28 long
    out = v.drop_specks(m)
    assert not out[5, 5] and out[20].sum() == 28
    assert not v.drop_specks(_z()).any()
