import app.envload  # noqa: F401
from app.copilot import llm

c = llm.providers()[0].client
try:
    ids = sorted(m.id for m in c.models.list().data)
    print(f"{len(ids)} models available to this key:")
    for i in ids:
        print(" ", i)
except Exception as e:
    print("models.list failed:", type(e).__name__, getattr(e, "status_code", ""))
