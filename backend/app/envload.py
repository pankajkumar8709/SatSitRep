"""Load ../.env into os.environ (values never printed). Usage: python -m app.envload <module> [args]"""
from __future__ import annotations

import os
import runpy
import sys
from pathlib import Path


def load(path: Path | None = None) -> None:
    p = path or Path(__file__).resolve().parents[2] / ".env"
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.split(" #", 1)[0].strip().strip('"').strip("'")
        os.environ.setdefault(k.strip(), v)


load()

if __name__ == "__main__" and len(sys.argv) > 1:
    mod = sys.argv[1]
    sys.argv = sys.argv[1:]
    runpy.run_module(mod, run_name="__main__")