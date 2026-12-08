from datetime import datetime, timedelta, timezone

import pytest

from app.pipeline.scenes import NoPairError, Pass, pick_pair, to_passes

EV = datetime(2023, 10, 4, tzinfo=timezone.utc)


def P(orbit, direction, when):
    return Pass(orbit, direction, when)


def test_same_orbit_k1():
    post = EV + timedelta(days=3)
    pair = pick_pair([P(33, "ASCENDING", post - timedelta(days=12)), P(33, "ASCENDING", post)], EV)
    assert pair.k == 1 and pair.pre.orbit == pair.post.orbit == 33


def test_rejects_mixed_orbits():
    post = EV + timedelta(days=3)
    with pytest.raises(NoPairError):
        pick_pair([P(33, "ASCENDING", post - timedelta(days=12)), P(41, "ASCENDING", post)], EV)


def test_rejects_mixed_direction():
    post = EV + timedelta(days=3)
    with pytest.raises(NoPairError):
        pick_pair([P(33, "ASCENDING", post - timedelta(days=12)), P(33, "DESCENDING", post)], EV)


def test_k2_when_k1_missing():
    post = EV + timedelta(days=5)
    pair = pick_pair([P(7, "DESCENDING", post - timedelta(days=24)), P(7, "DESCENDING", post)], EV)
    assert pair.k == 2


def test_prefers_smallest_gap():
    a_post, b_post = EV + timedelta(days=9), EV + timedelta(days=2)
    items = [P(1, "ASCENDING", a_post - timedelta(days=12)), P(1, "ASCENDING", a_post),
             P(2, "DESCENDING", b_post - timedelta(days=12)), P(2, "DESCENDING", b_post)]
    assert pick_pair(items, EV).post.orbit == 2


def test_pre_must_precede_event():
    post = EV + timedelta(days=3)
    with pytest.raises(NoPairError):
        pick_pair([P(5, "ASCENDING", post - timedelta(days=12) + timedelta(days=10)), P(5, "ASCENDING", post)], EV)


def test_post_too_late():
    post = EV + timedelta(days=20)
    with pytest.raises(NoPairError):
        pick_pair([P(5, "ASCENDING", post - timedelta(days=12)), P(5, "ASCENDING", post)], EV)


def test_to_passes_merges_slices():
    t = EV + timedelta(days=1)
    ps = to_passes([{"id": "a", "datetime": t, "orbit": 3, "direction": "ascending"},
                    {"id": "b", "datetime": t + timedelta(seconds=25), "orbit": 3, "direction": "ASCENDING"}])
    assert len(ps) == 1 and ps[0].products == ["a", "b"]