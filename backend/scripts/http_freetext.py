"""Ask free-text questions over real HTTP against the running API (empty Sikkim event: no pipeline data yet)."""
import re
import time

import httpx
from sqlalchemy import text

import app.envload  # noqa: F401
from app.copilot.protocol import has_digit
from app.db.session import admin_engine

with admin_engine().begin() as c:
    c.execute(text("DELETE FROM answer_cache"))
for q in ["Is any bridge likely impacted?", "Which settlements are cut off?", "How many buildings were hit?"]:
    t = time.perf_counter()
    r = httpx.post("http://127.0.0.1:8000/copilot/ask", json={"event_id": "sikkim-2023-10", "question": q, "lang": "en"}, timeout=150).json()
    model_text = "".join(s.get("text", "") for s in r["segments"] if s["type"] == "text")
    full = re.sub(r"\s+", " ", "".join(s.get("text") or s.get("value") or s.get("name") or "" for s in r["segments"])).strip()
    print(f"{q:<34} {time.perf_counter()-t:5.1f}s mode={r['mode']:<8} queries={len(r['query_ids'])} model_digits={has_digit(model_text)!s:<5} | {full}")
