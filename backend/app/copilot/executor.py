"""Run a guarded query as copilot_ro and log it. Returns a QueryResult with the stored query_id."""
from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import text

from app.copilot.guard import check_sql
from app.copilot.protocol import QueryResult
from app.db.session import api_engine, copilot_engine


def json_safe(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return v


def execute_guarded(event_id: int, sql: str, purpose: str = "", question: str = "", lang: str = "en") -> QueryResult:
    guarded = check_sql(sql)
    with copilot_engine().begin() as conn:
        # One round trip sets everything transaction-locally (is_local = true). Neon is ~270 ms away from India, so
        # round trips dominate latency. Read-only is enforced twice: this transaction and the copilot_ro grants.
        conn.execute(text("SELECT set_config('transaction_read_only', 'on', true), "
                          "set_config('statement_timeout', '5s', true), set_config('app.event_id', :e, true)"),
                     {"e": str(int(event_id))})
        res = conn.execute(text(guarded.sql))
        columns = list(res.keys())
        raw_rows = [list(r) for r in res.fetchall()]
    safe_rows = [[json_safe(c) for c in r] for r in raw_rows]
    with api_engine().begin() as conn:
        qid = conn.execute(
            text(
                "INSERT INTO query_log (event_id, question, lang, purpose, sql, result) "
                "VALUES (:e, :q, :l, :p, :s, CAST(:r AS jsonb)) RETURNING id"
            ),
            {
                "e": event_id, "q": question, "l": lang, "p": purpose, "s": guarded.sql,
                "r": json.dumps({"columns": columns, "rows": safe_rows, "row_count": len(safe_rows)}),
            },
        ).scalar_one()
    return QueryResult(query_id=int(qid), columns=columns, rows=raw_rows)