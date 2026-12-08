"""Ten suggested questions with fixed SQL. They work with no LLM, so the demo survives an outage.
Text is fixed per language; every number still arrives through the placeholder protocol."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from app.copilot.protocol import QueryResult


@dataclass(frozen=True)
class Canned:
    key: str
    questions: dict[str, str]
    sqls: list[str]
    build: Callable[[str, list[QueryResult]], str]


def _t(lang: str, en: str, hi: str) -> str:
    return hi if lang == "hi" else en


def _bullets(res: QueryResult, line: Callable[[int], str], limit: int = 5) -> str:
    n = min(len(res.rows), limit)
    return "".join(f"\n- {line(i)}" for i in range(n))


def _empty(lang: str) -> str:
    return _t(lang, "No matching records in this analysis.", "इस विश्लेषण में कोई मिलान रिकॉर्ड नहीं मिला।")


def _q1(lang, r):
    q = r[0].query_id
    return _t(lang, f"Flooded area (high and medium confidence): {{{{q{q}.flooded_km2}}}}.",
              f"बाढ़ग्रस्त क्षेत्र (उच्च और मध्यम विश्वास): {{{{q{q}.flooded_km2}}}}।")


def _q2(lang, r):
    q = r[0].query_id
    return _t(lang, f"Affected buildings: {{{{q{q}.affected_buildings}}}}.",
              f"प्रभावित इमारतें: {{{{q{q}.affected_buildings}}}}।")


def _q3(lang, r):
    cnt, lst = r
    if not lst.rows:
        return _empty(lang)
    head = _t(lang, f"Settlements unreachable by road to a hospital: {{{{q{cnt.query_id}.unreachable_settlements}}}}. Largest by building-count proxy:",
              f"अस्पताल तक सड़क से अलग-थलग बस्तियाँ: {{{{q{cnt.query_id}.unreachable_settlements}}}}। इमारत-गणना के अनुसार सबसे बड़ी:")
    q = lst.query_id
    body = _bullets(lst, lambda i: _t(lang,
        f"{{{{q{q}.rows[{i}].name}}}}: {{{{q{q}.rows[{i}].building_count}}}} buildings",
        f"{{{{q{q}.rows[{i}].name}}}}: {{{{q{q}.rows[{i}].building_count}}}} इमारतें"))
    return head + body


def _q4(lang, r):
    b = r[0]
    if not b.rows:
        return _empty(lang)
    q = b.query_id
    if not b.rows[0][b.columns.index("people_isolated")]:
        return _t(lang, "No single bridge failure cuts a settlement off from a hospital in the mapped road network.",
                  "मैप किए गए सड़क नेटवर्क में किसी एक पुल के टूटने से कोई बस्ती अस्पताल से अलग-थलग नहीं होती।")
    return _t(lang,
        f"Most critical bridge: {{{{q{q}.rows[0].name}}}}. Losing it isolates {{{{q{q}.rows[0].people_isolated}}}} buildings (building-count proxy) in {{{{q{q}.rows[0].settlements_isolated}}}} settlements.",
        f"सबसे महत्वपूर्ण पुल: {{{{q{q}.rows[0].name}}}}। इसके न रहने पर {{{{q{q}.rows[0].settlements_isolated}}}} बस्तियों की {{{{q{q}.rows[0].people_isolated}}}} इमारतें (इमारत-गणना) अलग-थलग होंगी।")


def _q5(lang, r):
    b = r[0]
    if not b.rows:
        return _empty(lang)
    q = b.query_id
    head = _t(lang, "Likely impacted bridges to repair first (buildings reconnected):",
              "पहले मरम्मत के लिए संभावित प्रभावित पुल (दोबारा जुड़ने वाली इमारतें):")
    return head + _bullets(b, lambda i: f"{{{{q{q}.rows[{i}].name}}}}: {{{{q{q}.rows[{i}].people_restorable}}}}", 3)


def _q6(lang, r):
    q = r[0].query_id
    return _t(lang, f"Flooded road length: {{{{q{q}.damaged_road_km}}}}.", f"बाढ़ से प्रभावित सड़क की लंबाई: {{{{q{q}.damaged_road_km}}}}।")


def _q7(lang, r):
    cnt, lst = r
    if not lst.rows:
        return _empty(lang)
    head = _t(lang, f"Settlements within 500 m of the flood: {{{{q{cnt.query_id}.near_flood_settlements}}}}. Nearest:",
              f"बाढ़ से 500 मीटर के भीतर की बस्तियाँ: {{{{q{cnt.query_id}.near_flood_settlements}}}}। सबसे नज़दीक:")
    q = lst.query_id
    return head + _bullets(lst, lambda i: f"{{{{q{q}.rows[{i}].name}}}}: {{{{q{q}.rows[{i}].metres_to_flood}}}}")


def _q8(lang, r):
    s = r[0]
    if not s.rows:
        return _empty(lang)
    q = s.query_id
    head = _t(lang, "Satellite scenes used:", "उपयोग किए गए उपग्रह दृश्य:")
    return head + _bullets(s, lambda i: _t(lang,
        f"{{{{q{q}.rows[{i}].sensor}}}} {{{{q{q}.rows[{i}].role}}}}, {{{{q{q}.rows[{i}].acquired_at}}}}, orbit {{{{q{q}.rows[{i}].relative_orbit}}}} {{{{q{q}.rows[{i}].direction}}}}",
        f"{{{{q{q}.rows[{i}].sensor}}}} {{{{q{q}.rows[{i}].role}}}}, {{{{q{q}.rows[{i}].acquired_at}}}}, कक्षा {{{{q{q}.rows[{i}].relative_orbit}}}} {{{{q{q}.rows[{i}].direction}}}}"), 6)


def _q9(lang, r):
    cnt, lst = r
    if not lst.rows:
        return _empty(lang)
    head = _t(lang, f"Settlements with no road data (excluded from cut-off counts): {{{{q{cnt.query_id}.no_road_settlements}}}}. Examples:",
              f"बिना सड़क डेटा वाली बस्तियाँ (अलग-थलग गणना से बाहर): {{{{q{cnt.query_id}.no_road_settlements}}}}। उदाहरण:")
    q = lst.query_id
    return head + _bullets(lst, lambda i: f"{{{{q{q}.rows[{i}].name}}}}")


def _q10(lang, r):
    c = r[0]
    if not c.rows:
        return _empty(lang)
    q = c.query_id
    head = _t(lang, "Flood area by confidence:", "विश्वास स्तर के अनुसार बाढ़ क्षेत्र:")
    return head + _bullets(c, lambda i: f"{{{{q{q}.rows[{i}].confidence}}}}: {{{{q{q}.rows[{i}].area_km2}}}}")


CANNED: list[Canned] = [
    Canned("area", {"en": "How much area is flooded?", "hi": "कितना क्षेत्र बाढ़ग्रस्त है?"},
           ["SELECT flooded_km2 FROM v_event_stats"], _q1),
    Canned("buildings", {"en": "How many buildings are affected?", "hi": "कितनी इमारतें प्रभावित हैं?"},
           ["SELECT affected_buildings FROM v_event_stats"], _q2),
    Canned("cutoff", {"en": "Which settlements are cut off from a hospital?", "hi": "कौन सी बस्तियाँ अस्पताल से कट गई हैं?"},
           ["SELECT unreachable_settlements FROM v_event_stats",
            "SELECT name, building_count, lon, lat FROM v_settlements WHERE status = 'unreachable' ORDER BY building_count DESC, name LIMIT 5"], _q3),
    Canned("bridge_top", {"en": "Which bridge isolates the most people if it fails?", "hi": "किस पुल के टूटने पर सबसे ज़्यादा लोग अलग-थलग होंगे?"},
           ["SELECT COALESCE(name, 'OSM way ' || osm_way_id::text) AS name, people_isolated, settlements_isolated, lon, lat FROM v_bridges ORDER BY rank LIMIT 1"], _q4),
    Canned("repair", {"en": "Which bridges should be repaired first?", "hi": "किन पुलों की मरम्मत पहले होनी चाहिए?"},
           ["SELECT COALESCE(name, 'OSM way ' || osm_way_id::text) AS name, people_restorable, lon, lat FROM v_bridges WHERE bridge_status IN ('likely_impacted','confirmed_destroyed') AND people_restorable > 0 ORDER BY people_restorable DESC LIMIT 3"], _q5),
    Canned("road_km", {"en": "How many road kilometres are flooded?", "hi": "कितने किलोमीटर सड़क बाढ़ में है?"},
           ["SELECT damaged_road_km FROM v_event_stats"], _q6),
    Canned("near_flood", {"en": "Which settlements are within 500 metres of the flood?", "hi": "कौन सी बस्तियाँ बाढ़ से 500 मीटर के भीतर हैं?"},
           ["SELECT COUNT(*) AS near_flood_settlements FROM v_settlement_flood_distance WHERE metres_to_flood <= 500",
            "SELECT d.name, d.metres_to_flood, s.lon, s.lat FROM v_settlement_flood_distance d JOIN v_settlements s ON s.settlement_id = d.settlement_id WHERE d.metres_to_flood <= 500 ORDER BY d.metres_to_flood, d.name LIMIT 5"], _q7),
    Canned("scenes", {"en": "What satellite data was used and when?", "hi": "कौन सा उपग्रह डेटा, कब का, उपयोग हुआ?"},
           ["SELECT sensor, role, acquired_at, relative_orbit, direction FROM v_scenes ORDER BY acquired_at"], _q8),
    Canned("no_road", {"en": "Which settlements have no road data?", "hi": "किन बस्तियों का सड़क डेटा नहीं है?"},
           ["SELECT COUNT(*) AS no_road_settlements FROM v_settlements WHERE status = 'no_road_data'",
            "SELECT name FROM v_settlements WHERE status = 'no_road_data' ORDER BY building_count DESC, name LIMIT 5"], _q9),
    Canned("confidence", {"en": "How confident is the flood map?", "hi": "बाढ़ मानचित्र पर कितना भरोसा है?"},
           ["SELECT confidence, SUM(area_km2) AS area_km2 FROM v_flood_extent WHERE kind = 'flood' GROUP BY confidence ORDER BY confidence"], _q10),
]

BY_KEY = {c.key: c for c in CANNED}