"""Trace a free-text copilot turn on a real event id. Usage: python -m scripts.trace_turn <slug> <lang> <question>"""
import json
import sys

from sqlalchemy import text

import app.envload  # noqa: F401
from app.copilot import agent, llm
from app.db.session import admin_engine

slug, lang, q = sys.argv[1], sys.argv[2], " ".join(sys.argv[3:])
real_chat, real_exec = llm.chat, agent._exec_tool


def tc(m, tools=None):
    msg, p = real_chat(m, tools)
    if not msg.tool_calls:
        print("FINAL RAW:", repr((msg.content or "")[:300]))
    return msg, p


def te(*a):
    out = real_exec(*a)
    print(f"TOOL {a[1]} {json.dumps(a[2])[:160]}\n   -> {json.dumps(out, default=str)[:220]}")
    return out


agent.llm.chat, agent._exec_tool = tc, te
with admin_engine().begin() as x:
    eid = x.execute(text("SELECT id FROM events WHERE slug=:s"), {"s": slug}).scalar()
    x.execute(text("DELETE FROM answer_cache WHERE event_id=:e"), {"e": eid})
r = agent.ask(eid, q, lang)
print("RESULT:", r["mode"], r["query_ids"], "".join(s.get("text") or s.get("value") or s.get("name") or "" for s in r["segments"])[:200])
