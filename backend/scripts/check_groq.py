"""Live Groq check: plain chat, then one tool call with the copilot's real tool schema. Prints no key."""
import json
import time

import app.envload  # noqa: F401
from app.copilot import llm
from app.copilot.agent import TOOLS

ps = llm.providers()
print("provider:", ps[0].name if ps else None, "| model:", ps[0].model if ps else None, "| status:", llm.llm_status())
t = time.perf_counter()
msg, _ = llm.chat([{"role": "user", "content": "Reply with the single word: ready"}])
print(f"chat ok in {time.perf_counter()-t:.2f}s ->", (msg.content or "").strip()[:40])
t = time.perf_counter()
msg, _ = llm.chat([
    {"role": "system", "content": "You answer flood questions only by calling run_sql on the view v_event_stats."},
    {"role": "user", "content": "How much area is flooded?"}], TOOLS)
calls = msg.tool_calls or []
print(f"tool call ok in {time.perf_counter()-t:.2f}s -> tools called:", [c.function.name for c in calls])
for c in calls:
    print("  args:", json.loads(c.function.arguments or "{}"))
