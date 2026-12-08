"""SQL guard for the copilot. Only a single SELECT over v_* views is allowed."""
from __future__ import annotations

from dataclasses import dataclass

import sqlglot
from sqlglot import exp

MAX_ROWS = 500
DENY_FUNCS = {
    "set_config", "current_setting", "pg_sleep", "pg_read_file", "pg_ls_dir", "lo_import", "lo_export",
    "dblink", "dblink_exec", "copy", "query_to_xml", "xpath", "pg_terminate_backend",
}


class GuardError(ValueError):
    """Raised with a short reason when a query is rejected."""


@dataclass(frozen=True)
class GuardedQuery:
    sql: str


def _func_name(node: exp.Expression) -> str:
    if isinstance(node, exp.Anonymous):
        return str(node.this).lower()
    return node.sql_name().lower() if hasattr(node, "sql_name") else ""


def check_sql(sql: str) -> GuardedQuery:
    if not sql or not sql.strip():
        raise GuardError("empty query")
    if "--" in sql or "/*" in sql:
        raise GuardError("comments are not allowed")
    try:
        statements = sqlglot.parse(sql, read="postgres")
    except sqlglot.errors.ParseError as e:  # pragma: no cover - message varies
        raise GuardError(f"cannot parse: {str(e)[:80]}") from e
    statements = [s for s in statements if s is not None]
    if len(statements) != 1:
        raise GuardError("exactly one statement is allowed")
    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.Union, exp.With)) and not isinstance(tree, exp.Subquery):
        raise GuardError("only SELECT is allowed")
    forbidden = (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter, exp.Command,
                 exp.Copy, exp.Set, exp.Into)
    for node in tree.walk():
        n = node[0] if isinstance(node, tuple) else node
        if isinstance(n, forbidden):
            raise GuardError("only SELECT is allowed")
    cte_names = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        name = (table.name or "").lower()
        if table.args.get("db") or table.args.get("catalog"):
            raise GuardError("schema-qualified tables are not allowed")
        if name in cte_names:
            continue
        if not name.startswith("v_"):
            raise GuardError(f"table '{name}' is not allowed; use v_* views")
    for fn in tree.find_all(exp.Func):
        name = _func_name(fn)
        if name in DENY_FUNCS or name.startswith("pg_") or name.startswith("lo_") or name.startswith("dblink"):
            raise GuardError(f"function '{name}' is not allowed")
    return GuardedQuery(sql=_apply_limit(tree))


def _apply_limit(tree: exp.Expression) -> str:
    limit = tree.args.get("limit")
    if limit is not None:
        try:
            current = int(limit.expression.name)
        except (ValueError, AttributeError):
            current = MAX_ROWS + 1
        if current <= MAX_ROWS:
            return tree.sql(dialect="postgres")
    return tree.limit(MAX_ROWS).sql(dialect="postgres")