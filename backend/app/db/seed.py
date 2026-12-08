"""Database setup and seeding.
  python -m app.db.seed --init                      apply schema, create demo events
  python -m app.db.seed --event sikkim-2023-10      run the pipeline for one event (uses data/cache)
  python -m app.db.seed --export                    write data/export/satsitrep.sql.gz (needs pg_dump)
  python -m app.db.seed --from-dump FILE            load a dump into DATABASE_URL (needs psql)"""
from __future__ import annotations

import argparse
import gzip
import math
import os
import subprocess
from pathlib import Path

from sqlalchemy import text

from app.db.session import _normalize, admin_engine

ROOT = Path(__file__).resolve().parents[3]
SCHEMA = Path(__file__).with_name("schema.sql")
EXPORT = ROOT / "data" / "export" / "satsitrep.sql.gz"
TABLES = ["events", "scenes", "flood_extent", "roads", "buildings", "settlements", "hospitals", "reachability",
          "bridge_criticality", "reference_confirmations", "validation_runs", "runs", "agent_events"]

# bbox: min_lon, min_lat, max_lon, max_lat. Approximate; refine only through DECISIONS.md.
EVENTS = [
    ("sikkim-2023-10", "Sikkim, Teesta valley (South Lhonak GLOF)", "सिक्किम, तीस्ता घाटी (साउथ ल्होनक GLOF)", "Sikkim", "2023-10-04", (88.38, 27.18, 88.78, 27.66)),
    ("himachal-2023-07", "Himachal, Beas valley (Kullu to Mandi)", "हिमाचल, ब्यास घाटी (कुल्लू से मंडी)", "Himachal Pradesh", "2023-07-10", (76.90, 31.65, 77.25, 32.00)),
    ("uttarakhand-2025-08", "Uttarakhand, Dharali and Harsil (Bhagirathi)", "उत्तराखंड, धराली और हर्षिल (भागीरथी)", "Uttarakhand", "2025-08-05", (78.65, 30.90, 78.95, 31.15)),
]


# Extra routing buffer in degrees (lon, lat) where 15 km reaches no hospital (DECISIONS D39).
ROUTING_BUFFER_DEG = {"uttarakhand-2025-08": (0.30, 0.25)}


def init() -> None:
    eng = admin_engine()
    with eng.begin() as c:
        exists = c.execute(text("SELECT to_regclass('public.events') IS NOT NULL")).scalar()
        if not exists:
            raw = SCHEMA.read_text(encoding="utf-8")
            conn = c.connection  # raw DBAPI connection runs the multi-statement script
            conn.cursor().execute(raw)
            print("schema applied")
        else:
            print("schema already present")
        for slug, name, name_hi, region, d, (a, b, cc, e) in EVENTS:
            ex, ey = ROUTING_BUFFER_DEG.get(slug) or (0.135 / math.cos(math.radians((b + e) / 2)), 0.135)
            c.execute(text(
                "INSERT INTO events (slug, name, name_hi, region, event_date, bbox, routing_bbox, status) VALUES "
                "(:s,:n,:h,:r,:d,ST_MakeEnvelope(:a,:b,:c,:e,4326), ST_Expand(ST_MakeEnvelope(:a,:b,:c,:e,4326), :ex, :ey), 'pending') "
                "ON CONFLICT (slug) DO NOTHING"),
                {"s": slug, "n": name, "h": name_hi, "r": region, "d": d, "a": a, "b": b, "c": cc, "e": e, "ex": ex, "ey": ey})
    print("events ready:", ", ".join(e[0] for e in EVENTS))
    setup_copilot_role()


COPILOT_VIEWS = ["v_event_stats", "v_flood_extent", "v_roads", "v_buildings", "v_settlements", "v_bridges", "v_hospitals",
                 "v_scenes", "v_validation", "v_settlement_flood_distance"]


def _password_conflict(pw: str) -> str | None:
    """If DATABASE_URL_COPILOT is a real URL whose password differs from COPILOT_RO_PASSWORD, the copilot would log in
    with a password the role does not have. Returns a plain explanation, never the passwords."""
    from urllib.parse import unquote, urlsplit

    explicit = os.environ.get("DATABASE_URL_COPILOT", "").strip()
    if not explicit or "YOUR_HOST" in explicit:
        return None
    url_pw = unquote(urlsplit(explicit).password or "")
    if url_pw == pw:
        return None
    hint = " COPILOT_RO_PASSWORD looks URL-encoded; write the plain password." if unquote(pw) != pw and unquote(pw) == url_pw else ""
    return ("DATABASE_URL_COPILOT contains a different password from COPILOT_RO_PASSWORD." + hint +
            " Put the plain password in COPILOT_RO_PASSWORD and leave DATABASE_URL_COPILOT empty (it is built for you).")


def setup_copilot_role(dry_run: bool = False) -> None:
    """Create or update the read-only copilot_ro login: SELECT on v_* views only, nothing else. Idempotent.
    dry_run executes everything inside a transaction and rolls it back."""
    pw = os.environ.get("COPILOT_RO_PASSWORD", "")
    if not pw:
        print("COPILOT_RO_PASSWORD not set; copilot role skipped")
        return
    conflict = _password_conflict(pw)
    if conflict:
        raise SystemExit(f"Copilot role not changed. {conflict}")
    eng = admin_engine()
    with eng.connect() as c:
        tx = c.begin()
        lit = c.execute(text("SELECT quote_literal(:p)"), {"p": pw}).scalar()  # role DDL cannot take bind parameters
        exists = c.execute(text("SELECT 1 FROM pg_roles WHERE rolname = 'copilot_ro'")).scalar()
        verb = "ALTER" if exists else "CREATE"
        try:
            # Raw cursor with no parameters: the driver then does not treat % in the password as a placeholder,
            # and SQLAlchemy cannot echo the statement (it contains the password) in an error.
            # Role attributes already default to NOSUPERUSER etc.; hosted Postgres forbids setting them explicitly.
            c.connection.cursor().execute(f"{verb} ROLE copilot_ro WITH LOGIN PASSWORD {lit}")
        except Exception as e:
            tx.rollback()
            d = getattr(e, "diag", None)
            msg = (getattr(d, "message_primary", None) or type(e).__name__).replace(pw, "***")
            raise RuntimeError(f"{verb} ROLE copilot_ro failed: {msg}") from None
        db = c.execute(text("SELECT current_database()")).scalar()
        c.exec_driver_sql(f'GRANT CONNECT ON DATABASE "{db}" TO copilot_ro')
        c.exec_driver_sql("GRANT USAGE ON SCHEMA public TO copilot_ro")
        c.exec_driver_sql("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM copilot_ro")
        c.exec_driver_sql("GRANT SELECT ON " + ", ".join(COPILOT_VIEWS) + " TO copilot_ro")
        if dry_run:
            tx.rollback()
            print(f"dry run ok: {verb} ROLE copilot_ro and grants would succeed (rolled back, nothing changed)")
            return
        tx.commit()
    print(f"copilot_ro {'updated' if exists else 'created'}: SELECT on {len(COPILOT_VIEWS)} views")


API_WRITE_TABLES = ["query_log", "answer_cache", "sitreps"]


def setup_api_role() -> None:
    """Create or update the deployed API login `satsitrep_api` (API_RO_PASSWORD): read every table, write only the three
    tables the API logs to. No DDL, no write on pipeline data, so a leaked API credential cannot change results."""
    pw = os.environ.get("API_RO_PASSWORD", "")
    if not pw:
        raise SystemExit("API_RO_PASSWORD is not set")
    with admin_engine().connect() as c:
        tx = c.begin()
        lit = c.execute(text("SELECT quote_literal(:p)"), {"p": pw}).scalar()
        exists = c.execute(text("SELECT 1 FROM pg_roles WHERE rolname = 'satsitrep_api'")).scalar()
        verb = "ALTER" if exists else "CREATE"
        try:
            c.connection.cursor().execute(f"{verb} ROLE satsitrep_api WITH LOGIN PASSWORD {lit}")
        except Exception as e:
            tx.rollback()
            d = getattr(e, "diag", None)
            raise RuntimeError(f"{verb} ROLE satsitrep_api failed: {(getattr(d, 'message_primary', None) or type(e).__name__).replace(pw, '***')}") from None
        db = c.execute(text("SELECT current_database()")).scalar()
        c.exec_driver_sql(f'GRANT CONNECT ON DATABASE "{db}" TO satsitrep_api')
        c.exec_driver_sql("GRANT USAGE ON SCHEMA public TO satsitrep_api")
        c.exec_driver_sql("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM satsitrep_api")
        c.exec_driver_sql("GRANT SELECT ON ALL TABLES IN SCHEMA public TO satsitrep_api")
        c.exec_driver_sql("GRANT INSERT, UPDATE ON " + ", ".join(API_WRITE_TABLES) + " TO satsitrep_api")
        c.exec_driver_sql("GRANT USAGE, SELECT ON SEQUENCE query_log_id_seq, sitreps_id_seq TO satsitrep_api")
        tx.commit()
    print(f"satsitrep_api {'updated' if exists else 'created'}: SELECT everywhere, INSERT/UPDATE on {', '.join(API_WRITE_TABLES)}")


def _pg_url() -> str:
    return _normalize(os.environ["DATABASE_URL"]).replace("postgresql+psycopg://", "postgresql://")


def export_dump() -> None:
    EXPORT.parent.mkdir(parents=True, exist_ok=True)
    args = ["pg_dump", "--data-only", "--column-inserts", "--no-owner"] + [f"--table={t}" for t in TABLES] + [_pg_url()]
    out = subprocess.run(args, check=True, capture_output=True)
    with gzip.open(EXPORT, "wb") as f:
        f.write(out.stdout)
    print("wrote", EXPORT, f"{EXPORT.stat().st_size / 1e6:.1f} MB")


def from_dump(path: Path) -> None:
    sql = gzip.open(path, "rb").read() if str(path).endswith(".gz") else path.read_bytes()
    init()  # schema and events first; dump rows replace them
    with admin_engine().begin() as c:
        c.execute(text("TRUNCATE " + ", ".join(TABLES) + " RESTART IDENTITY CASCADE"))
    subprocess.run(["psql", _pg_url(), "-v", "ON_ERROR_STOP=1", "-q"], input=sql, check=True)
    print("dump loaded")


def size_report() -> None:
    with admin_engine().connect() as c:
        for t, mb in c.execute(text("SELECT relname, pg_total_relation_size(relid)/1048576.0 FROM pg_catalog.pg_statio_user_tables ORDER BY 2 DESC LIMIT 10")):
            print(f"{t:28s} {mb:8.1f} MB")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--init", action="store_true")
    ap.add_argument("--event")
    ap.add_argument("--export", action="store_true")
    ap.add_argument("--from-dump", type=Path)
    ap.add_argument("--api-role", action="store_true", help="create the least-privilege API login (needs API_RO_PASSWORD)")
    ap.add_argument("--size", action="store_true", help="print table sizes (free-tier cap check)")
    a = ap.parse_args()
    if a.init:
        init()
    if a.event:
        from app.agents.orchestrator import run  # pipeline deps
        run(a.event)
    if a.export:
        export_dump()
    if a.from_dump:
        from_dump(a.from_dump)
    if a.api_role:
        setup_api_role()
    if a.size:
        size_report()


if __name__ == "__main__":
    main()