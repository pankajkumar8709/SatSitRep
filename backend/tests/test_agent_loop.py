"""Copilot loop limits with a fake LLM and fake SQL executor (no network, no database)."""
import json
from types import SimpleNamespace as NS

from app.copilot import agent
from app.copilot.protocol import QueryResult


def tool_msg(sql="SELECT flooded_km2 FROM v_event_stats", n=1):
    calls = [NS(id=f"c{i}", function=NS(name="run_sql", arguments=json.dumps({"sql": sql, "purpose": "t"}))) for i in range(n)]
    return NS(tool_calls=calls, content="")


def final(text):
    return NS(tool_calls=None, content=text)


class FakeExec:
    def __init__(self):
        self.n = 0

    def __call__(self, event_id, sql, purpose="", question="", lang="en"):
        self.n += 1
        return QueryResult(100 + self.n, ["flooded_km2"], [[12.34]])


def run(monkeypatch, script):
    it = iter(script)
    seen_tools = []

    def chat(messages, tools=None):
        seen_tools.append(tools is not None)
        return next(it), "groq"

    ex = FakeExec()
    monkeypatch.setattr(agent.llm, "chat", chat)
    monkeypatch.setattr(agent, "execute_guarded", ex)
    return agent._run_llm(1, "q", "en"), ex, seen_tools


def test_normal_answer(monkeypatch):
    r, ex, _ = run(monkeypatch, [tool_msg(), final("Flooded: {{q101.flooded_km2}}.")])
    assert r["mode"] == "llm" and r["query_ids"] == [101] and ex.n == 1
    assert [s for s in r["segments"] if s["type"] == "figure"][0]["value"] == "12.3"


def test_query_budget_enforced(monkeypatch):
    # model asks for 10 queries in one message; only MAX_TOOL_CALLS run, then tools are withdrawn
    r, ex, tools = run(monkeypatch, [tool_msg(n=10), final("Done {{q101.flooded_km2}}")])
    assert ex.n == agent.MAX_TOOL_CALLS
    assert tools == [True, False]


def test_infinite_tool_loop_terminates(monkeypatch):
    script = [tool_msg()] * (agent.MAX_LLM_TURNS + 5)
    r, ex, _ = run(monkeypatch, script)
    assert r["segments"][0]["text"]  # safe fallback, not a hang
    assert ex.n <= agent.MAX_TOOL_CALLS


def test_digit_rejected_then_rewritten(monkeypatch):
    r, _, _ = run(monkeypatch, [tool_msg(), final("Flooded: 12.3 km2"), final("Flooded: {{q101.flooded_km2}}")])
    assert r["mode"] == "llm" and any(s["type"] == "figure" for s in r["segments"])


def test_digit_twice_gives_safe_fallback(monkeypatch):
    r, _, _ = run(monkeypatch, [tool_msg(), final("12"), final("still 12")])
    assert r["query_ids"] == [] and "verified" in r["segments"][0]["text"]


def test_sitrep_tool_not_offered():
    assert {t["function"]["name"] for t in agent.TOOLS} == {"list_views", "describe_view", "run_sql"}

def test_refusal_key_appended_to_answer_is_stripped(monkeypatch):
    r, _, _ = run(monkeypatch, [tool_msg(), final("No settlement is cut off in this analysis. REFUSE_NO_DATA")])
    text = "".join(s.get("text", "") for s in r["segments"])
    assert "REFUSE" not in text and text.startswith("No settlement is cut off")


def test_bare_refusal_uses_fixed_text(monkeypatch):
    r, _, _ = run(monkeypatch, [final("REFUSE_OTHER_EVENT.")])
    assert "only for the event" in r["segments"][0]["text"]