"""Tiny i18n helper: JSON dictionaries, no library."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

_DIR = Path(__file__).parent


@lru_cache
def _load(lang: str) -> dict[str, str]:
    p = _DIR / f"{lang}.json"
    return json.loads(p.read_text(encoding="utf-8"))


def t(lang: str, key: str) -> str:
    lang = "hi" if lang == "hi" else "en"
    d = _load(lang)
    return d.get(key) or _load("en").get(key, key)