"""Copilot agent: tool loop with the SQL guard, then placeholder substitution."""
from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy import text

from app.copilot import llm
from app.copilot.canned import BY_KEY, CANNED
from app.copilot.executor import execute_guarded
from app.copilot.guard import GuardError
from app.copilot.protocol import ProtocolError, QueryResult, render
from app.db.session import api_engine
from app.i18n import t

MAX_TOOL_CALLS = 6  # database queries per question; each one is ~2 s from India to Neon us-east-2
MAX_LLM_TURNS = 10  # hard stop for the loop, whatever the model does

VIEW_DOCS = {
    "v_event_stats": "One row: flooded_km2, damaged_road_km, affected_buildings, flooded_bridges, unreachable_settlements, delayed_settlements",
    "v_flood_extent": "kind (flood|debris_candidate), confidence (high|medium|low), method, area_km2",
    "v_roads": "road_id, osm_id, name, road_class, length_m, is_bridge, bridge_status, flooded, flood_conf",
    "v_buildings": "affected (bool), flood_conf, building_count (grouped counts)",
    "v_settlements": "settlement_id, name, name_hi, place_type, building_count, status (ok|delayed|unreachable|no_road_data|no_pre_access), pre_minutes, post_minutes, nearest_hospital, lon, lat",
    "v_bridges": "bridge_id, rank, name, osm_way_id, bridge_status, people_isolated, settlements_isolated, people_restorable, lon, lat",
    "v_hospitals": "hospital_id, name, facility_type, lon, lat",
    "v_scenes": "sensor, role (pre|post), acquired_at, relative_orbit, direction",
    "v_validation": "reference_name, reference_date, iou, precision, recall, f1, failure_note",
    "v_settlement_flood_distance": "settlement_id, name, metres_to_flood",
}

SYSTEM_PROMPT = """You are the SatSitRep copilot for flood response. You answer only from database
query results obtained with your tools for the current event.

Rules:
1. Never write a digit or a number word. For every figure, date, count, distance,
   time, or name that comes from data, write a token {{{{qID.column}}}} or
   {{{{qID.rows[N].column}}}} where qID is the query_id returned by run_sql.
2. Never estimate, round, convert units, or add up numbers yourself. If you need a
   total, compute it in SQL and token the result.
3. A bridge inside the flood mask is "likely impacted". Never write "destroyed",
   "collapsed", or "washed away" unless a query returns bridge_status = 'confirmed_destroyed'.
4. If the views cannot answer the question, reply exactly with the refusal key
   REFUSE_NO_DATA. If the question is about another place or event, reply exactly
   with REFUSE_OTHER_EVENT.
5. "People" means the building-count proxy. Say "buildings" or "building-count proxy".
6. Reply in {lang_name}. Short, plain sentences. Bullet points are allowed. No
   numbered lists. No greetings.
7. After facts, add one line naming the sensor and data dates using tokens from v_scenes.

Token format. Every run_sql result gives a "token_prefix" such as "q48". Use it exactly:
  {{{{q48.building_count}}}} is the first row; {{{{q48.rows[1].name}}}} is the second row.
Place names are data too: write {{{{q48.name}}}}, never the name itself.
Example answer: "{{{{q48.name}}}} is unreachable by road. It has {{{{q48.building_count}}}} buildings."
If a query returns row_count 0, there is nothing to cite: say so in words with no token, for example
"No bridge is likely impacted in this analysis." Never write a token for a query that returned no rows.
"""

TOOLS = [
    {"type": "function", "function": {"name": "list_views", "description": "List the views you may query.",
                                       "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "describe_view", "description": "Columns and a one-line meaning for a view.",
                                       "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}}},
    {"type": "function", "function": {"name": "run_sql", "description": "Run one read-only SELECT on v_* views. Returns query_id and rows.",
                                       "parameters": {"type": "object", "properties": {"sql": {"type": "string"}, "purpose": {"type": "string"}},
                                                      "required": ["sql", "purpose"]}}},
]


def _result_for_model(res: QueryResult) -> dict[str, Any]:
    from app.copilot.executor import json_safe
    return {"query_id": res.query_id, "token_prefix": f"q{res.query_id}", "columns": res.columns,
            "rows": [[json_safe(c) for c in r] for r in res.rows[:30]], "row_count": len(res.rows)}


def _normalize(q: str) -> str:
    return " ".join(q.lower().split())


def _cache_get(event_id: int, q: str, lang: str) -> dict[str, Any] | None:
    with api_engine().connect() as c:
        row = c.execute(text("SELECT response FROM answer_cache WHERE event_id=:e AND question_norm=:q AND lang=:l"),
                        {"e": event_id, "q": _normalize(q), "l": lang}).first()
    return row[0] if row else None


def _cache_put(event_id: int, q: str, lang: str, resp: dict[str, Any]) -> None:
    with api_engine().begin() as c:
        c.execute(text("INSERT INTO answer_cache (event_id, question_norm, lang, response) VALUES (:e,:q,:l,CAST(:r AS jsonb)) "
                       "ON CONFLICT (event_id, question_norm, lang) DO UPDATE SET response=EXCLUDED.response, created_at=now()"),
                  {"e": event_id, "q": _normalize(q), "l": lang, "r": json.dumps(resp)})


def _fixed(lang: str, key: str, mode: str) -> dict[str, Any]:
    return {"mode": mode, "cached": False, "query_ids": [],
            "segments": [{"type": "text", "text": t(lang, key)}]}


def answer_canned(event_id: int, key: str, lang: str) -> dict[str, Any]:
    c = BY_KEY[key]
    results = [execute_guarded(event_id, s, purpose=f"canned:{key}", question=c.questions[lang], lang=lang) for s in c.sqls]
    raw = c.build(lang, results)
    segments = render(raw, {r.query_id: r for r in results}, trusted=True, lang=lang)
    return {"mode": "template", "cached": False, "query_ids": [r.query_id for r in results], "segments": segments}


def _match_canned(question: str, lang: str) -> str | None:
    n = _normalize(question)
    for c in CANNED:
        if _normalize(c.questions[lang]) == n or _normalize(c.questions["en"]) == n:
            return c.key
    return None


def _run_llm(event_id: int, question: str, lang: str) -> dict[str, Any]:
    lang_name = "Hindi" if lang == "hi" else "English"
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT.format(lang_name=lang_name)
         + "\nViews and columns (query them directly):\n" + "\n".join(f"- {k}: {v}" for k, v in VIEW_DOCS.items())},
        {"role": "user", "content": question},
    ]
    results: dict[int, QueryResult] = {}
    queries = 0
    rewrote = False
    for _turn in range(MAX_LLM_TURNS):
        budget_left = queries < MAX_TOOL_CALLS
        msg, _ = llm.chat(messages, TOOLS if budget_left else None)
        if msg.tool_calls:
            messages.append({"role": "assistant", "content": msg.content or "",
                             "tool_calls": [{"id": tc.id, "type": "function",
                                             "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                                            for tc in msg.tool_calls]})
            for tc in msg.tool_calls:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                if tc.function.name == "run_sql" and queries >= MAX_TOOL_CALLS:
                    out: dict[str, Any] = {"error": "query budget used up; answer now from the results you have"}
                else:
                    if tc.function.name == "run_sql":
                        queries += 1
                    out = _exec_tool(event_id, tc.function.name, args, question, lang, results)
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": json.dumps(out)})
            continue
        raw = (msg.content or "").strip()
        bare = raw.strip(" .")
        if bare not in ("REFUSE_NO_DATA", "REFUSE_OTHER_EVENT"):
            # a refusal key appended to a real answer must never reach the user
            raw = re.sub(r"\s*\bREFUSE_(?:NO_DATA|OTHER_EVENT)\b\.?", "", raw).strip()
        else:
            raw = bare
        if not raw:
            return _fixed(lang, "copilot.refuse_no_data", "llm")
        if raw in ("REFUSE_NO_DATA", "REFUSE_OTHER_EVENT"):
            key = "copilot.refuse_no_data" if raw == "REFUSE_NO_DATA" else "copilot.refuse_other_event"
            return _fixed(lang, key, "llm")
        try:
            segments = render(raw, results, lang=lang)
            return {"mode": "llm", "cached": False, "query_ids": sorted(results), "segments": segments}
        except ProtocolError as e:
            if rewrote:
                return _fixed(lang, "copilot.unsafe_answer", "llm")
            rewrote = True
            messages.append({"role": "assistant", "content": raw})
            messages.append({"role": "user", "content": (
                f"Rejected: {e}. Rewrite the same answer. Do not type any digit or any value from the results, "
                "including names and dates. Replace each one with its token, for example {{q12.name}} or {{q12.rows[1].building_count}}.")})
    return _fixed(lang, "copilot.unsafe_answer", "llm")  # loop limit reached


def _exec_tool(event_id: int, name: str, args: dict[str, Any], question: str, lang: str,
               results: dict[int, QueryResult]) -> dict[str, Any]:
    if name == "list_views":
        return {"views": list(VIEW_DOCS)}
    if name == "describe_view":
        n = str(args.get("name", ""))
        return {"view": n, "columns": VIEW_DOCS.get(n, "unknown view")}
    if name == "run_sql":
        try:
            res = execute_guarded(event_id, str(args.get("sql", "")), str(args.get("purpose", "")), question, lang)
        except GuardError as e:
            return {"error": f"rejected: {e}"}
        except Exception as e:  # DB error, timeout
            return {"error": f"query failed: {str(e)[:120]}"}
        results[res.query_id] = res
        return _result_for_model(res)
    return {"error": "unknown tool"}


def ask(event_id: int, question: str, lang: str, question_key: str | None = None) -> dict[str, Any]:
    lang = "hi" if lang == "hi" else "en"
    question = question.strip()[:400]
    if not question and not question_key:
        return _fixed(lang, "copilot.empty", "template")
    key = question_key if question_key in BY_KEY else _match_canned(question, lang)
    cached = _cache_get(event_id, question or key or "", lang)
    if cached:
        cached["cached"] = True
        return cached
    if key:  # suggested questions never need the LLM
        resp = answer_canned(event_id, key, lang)
        _cache_put(event_id, question or key, lang, resp)
        return resp
    if not llm.providers():
        return _fixed(lang, "copilot.offline", "template")
    try:
        resp = _run_llm(event_id, question, lang)
    except RuntimeError:
        return _fixed(lang, "copilot.offline", "template")
    if resp["mode"] == "llm" and resp["query_ids"]:
        _cache_put(event_id, question, lang, resp)
    return resp