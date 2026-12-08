import numpy as np

from app.pipeline.flood import Inputs, classify, run_gates


def make(h=60, w=60):
    z = lambda v: np.full((h, w), v, float)  # noqa: E731
    return Inputs(pre_vv=z(-8), pre_vh=z(-14), post_vv=z(-8), post_vh=z(-14), slope=z(1), hand=z(2),
                  lia=z(40), shadow=np.zeros((h, w)), valid=np.ones((h, w), bool))


def flood(i, sl):
    i.post_vv[sl] = -22
    i.post_vh[sl] = -26


def test_flat_flood_detected():
    i = make(); flood(i, (slice(10, 40), slice(10, 40)))
    g = run_gates(i)
    assert g.mask[20, 20] and not g.mask[50, 50]


def test_steep_slope_removed():
    i = make(); flood(i, (slice(10, 40), slice(10, 40))); i.slope[:] = 25
    assert not run_gates(i).mask.any()


def test_high_hand_removed():
    i = make(); flood(i, (slice(10, 40), slice(10, 40))); i.hand[:] = 40
    assert not run_gates(i).mask.any()


def test_radar_shadow_removed():
    i = make(); flood(i, (slice(10, 40), slice(10, 40))); i.shadow[:] = 1
    assert not run_gates(i).mask.any()


def test_layover_removed():
    i = make(); flood(i, (slice(10, 40), slice(10, 40))); i.lia[:] = 10
    assert not run_gates(i).mask.any()


def test_permanent_water_removed():
    i = make(); i.pre_vv[:] = -20; i.pre_vh[:] = -25; flood(i, (slice(10, 40), slice(10, 40)))
    assert not run_gates(i).mask.any()


def test_small_blob_dropped():
    i = make(); flood(i, (slice(10, 14), slice(10, 14)))
    assert not run_gates(i).mask.any()


def test_high_confidence_for_deep_flat_low_water():
    i = make(); flood(i, (slice(10, 50), slice(10, 50)))
    g = run_gates(i)
    cls = classify(g.mask, g, i)
    assert cls[30, 30] == 3


def test_medium_when_hand_between_8_and_15():
    i = make(); flood(i, (slice(10, 50), slice(10, 50))); i.hand[:] = 12
    g = run_gates(i)
    assert classify(g.mask, g, i)[30, 30] == 2

def _inputs_from_linear(pre_vv, pre_vh, post_vv, post_vh):
    from app.pipeline.flood import prepare_band

    b = {}
    finite = np.ones(pre_vv.shape, bool)
    for k, v in (("pre_vv", pre_vv), ("pre_vh", pre_vh), ("post_vv", post_vv), ("post_vh", post_vh)):
        b[k], ok = prepare_band(v, 5)
        finite &= ok
    h, w = pre_vv.shape
    z = lambda v: np.full((h, w), v, float)  # noqa: E731
    return Inputs(**b, slope=z(1), hand=z(2), lia=z(40), shadow=np.zeros((h, w)), valid=finite)


def test_missing_post_pixels_are_not_flood():
    """NaN in the post image outside radar shadow must never become flood (old code filled NaN with -35 dB)."""
    land_vv, land_vh = np.full((60, 60), 0.15), np.full((60, 60), 0.04)   # about -8 dB and -14 dB
    post_vv, post_vh = land_vv.copy(), land_vh.copy()
    post_vv[10:40, 10:40] = np.nan
    post_vh[10:40, 10:40] = np.nan
    i = _inputs_from_linear(land_vv, land_vh, post_vv, post_vh)
    assert np.isfinite(i.post_vv).all()            # filled, not NaN
    assert not i.valid[20, 20] and i.valid[50, 50]  # missing pixels marked invalid
    assert not run_gates(i).mask.any()


def test_real_flood_still_detected_after_prepare():
    land_vv, land_vh = np.full((60, 60), 0.15), np.full((60, 60), 0.04)
    post_vv, post_vh = land_vv.copy(), land_vh.copy()
    post_vv[10:50, 10:50] = 0.005                  # about -23 dB
    post_vh[10:50, 10:50] = 0.001                  # -30 dB
    g = run_gates(_inputs_from_linear(land_vv, land_vh, post_vv, post_vh))
    assert g.mask[30, 30] and not g.mask[55, 55]