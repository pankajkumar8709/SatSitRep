"""Every canned (suggested) question must render through the placeholder protocol in both languages."""
import re

import pytest

from app.copilot.canned import CANNED
from app.copilot.protocol import QueryResult, render

ROWS = {
    "flooded_km2": [42.66], "damaged_road_km": [3.04], "affected_buildings": [1234], "unreachable_settlements": [7],
    "name": ["Singtam"], "building_count": [120], "lon": [88.5], "lat": [27.2], "people_isolated": [300], "settlements_isolated": [4],
    "people_restorable": [150], "near_flood_settlements": [3], "metres_to_flood": [250], "sensor": ["S1"], "role": ["post"],
    "acquired_at": ["2023-10-06"], "relative_orbit": [33], "direction": ["ASCENDING"], "no_road_settlements": [2], "confidence": ["high"],
    "area_km2": [10.5],
}


def fake(sql: str, qid: int) -> QueryResult:
    sel = sql.split("FROM")[0]
    cols = [c for c in ROWS if re.search(rf"\b{c}\b", sel)]
    n = 3
    return QueryResult(qid, cols, [[ROWS[c][0] for c in cols] for _ in range(n)])


@pytest.mark.parametrize("canned", CANNED, ids=[c.key for c in CANNED])
@pytest.mark.parametrize("lang", ["en", "hi"])
def test_canned_renders(canned, lang):
    results = [fake(s, 100 + i) for i, s in enumerate(canned.sqls)]
    raw = canned.build(lang, results)
    segs = render(raw, {r.query_id: r for r in results}, trusted=True)
    assert any(s["type"] in ("figure", "place") for s in segs)
    assert all("query_id" in s for s in segs if s["type"] != "text")


def test_ten_questions_in_both_languages():
    assert len(CANNED) == 10
    assert all(c.questions["en"] and c.questions["hi"] for c in CANNED)