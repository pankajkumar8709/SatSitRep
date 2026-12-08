"""Placeholder protocol: the model writes tokens, code writes numbers."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

TOKEN_RE = re.compile(r"\{\{\s*q?(\d+)\.(?:rows\[(\d+)\]\.)?([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")  # {{q12.col}} or {{12.col}}
DIGIT_RE = re.compile(r"[0-9\u0966-\u096F]")  # Latin and Devanagari digits


class ProtocolError(ValueError):
    pass


@dataclass(frozen=True)
class QueryResult:
    query_id: int
    columns: list[str]
    rows: list[list[Any]]

    def cell(self, row: int, column: str) -> Any:
        if column not in self.columns:
            raise ProtocolError(f"unknown column {column}")
        if row >= len(self.rows):
            raise ProtocolError("row out of range")
        return self.rows[row][self.columns.index(column)]


def indian_group(n: int) -> str:
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts + [tail])
    return ("-" if n < 0 else "") + s


HI_MONTHS = ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"]
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}([T ][0-9:.]+)?([+-]\d{2}:?\d{2}|Z)?$")


def format_date(d: date, lang: str = "en") -> str:
    if lang == "hi":
        return f"{d.day:02d} {HI_MONTHS[d.month - 1]} {d.year}"
    return d.strftime("%d %b %Y")


def format_value(column: str, value: Any, lang: str = "en") -> tuple[str, str]:
    """Return (text, unit). Formatting is done here, never by the model."""
    if value is None:
        return "-", ""
    if isinstance(value, (datetime, date)):
        return format_date(value, lang), ""
    if isinstance(value, str) and ISO_DATE_RE.match(value):
        try:
            return format_date(datetime.fromisoformat(value.replace("Z", "+00:00")), lang), ""
        except ValueError:
            pass
    if isinstance(value, bool):
        return ("yes" if value else "no"), ""
    if isinstance(value, (int, float, Decimal)):
        col = column.lower()
        num = float(value)
        if col.endswith("_km2"):
            return f"{num:,.1f}", "km\u00b2"
        if col.endswith("_km"):
            return f"{num:,.1f}", "km"
        if col.endswith("_pct"):
            return f"{num:.1f}", "%"
        if col.endswith("_min") or col.endswith("_minutes"):
            return indian_group(round(num)), "min"
        if col.endswith("_m") or col.endswith("metres_to_flood"):
            return indian_group(round(num)), "m"
        if col in {"iou", "precision", "recall", "f1"}:
            return f"{num:.2f}", ""
        if float(num).is_integer():
            return indian_group(int(num)), ""
        return f"{num:.1f}", ""
    return str(value), ""


def has_digit(text: str) -> bool:
    return bool(DIGIT_RE.search(text))


def render(raw: str, results: dict[int, QueryResult], trusted: bool = False, lang: str = "en") -> list[dict[str, Any]]:
    """Turn text into UI segments. Raises ProtocolError on any bare digit (unless trusted: fixed templates\n    written by us, never model output) or unknown token."""
    if not trusted and has_digit(TOKEN_RE.sub("", raw)):
        raise ProtocolError("model wrote a digit")
    segments: list[dict[str, Any]] = []
    pos = 0
    for m in TOKEN_RE.finditer(raw):
        if m.start() > pos:
            segments.append({"type": "text", "text": raw[pos:m.start()]})
        qid, row, col = int(m.group(1)), int(m.group(2) or 0), m.group(3)
        res = results.get(qid)
        if res is None:
            raise ProtocolError(f"unknown query q{qid}")
        value = res.cell(row, col)
        text, unit = format_value(col, value, lang)
        if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
            segments.append({"type": "figure", "value": text, "unit": unit, "query_id": qid, "column": col})
        elif col == "name" or col.endswith("_name"):
            seg: dict[str, Any] = {"type": "place", "name": text, "query_id": qid}
            if "lon" in res.columns and "lat" in res.columns:
                seg["lon"] = res.cell(row, "lon")
                seg["lat"] = res.cell(row, "lat")
            segments.append(seg)
        else:
            segments.append({"type": "figure", "value": text, "unit": unit, "query_id": qid, "column": col})
        pos = m.end()
    if pos < len(raw):
        segments.append({"type": "text", "text": raw[pos:]})
    return segments