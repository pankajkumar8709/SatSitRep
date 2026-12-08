import pytest

from app.copilot.guard import GuardError, check_sql


@pytest.mark.parametrize("sql", [
    "DROP TABLE roads",
    "SELECT 1; DROP TABLE roads",
    "SELECT * FROM v_event_stats; SELECT * FROM v_roads",
    "INSERT INTO query_log (sql) VALUES ('x')",
    "UPDATE events SET name='x'",
    "DELETE FROM roads",
    "SELECT * FROM roads",
    "SELECT * FROM events",
    "SELECT * FROM public.v_roads",
    "SELECT pg_sleep(10)",
    "SELECT * FROM v_roads WHERE name = (SELECT current_setting('app.event_id'))",
    "SELECT set_config('app.event_id','2',false)",
    "SELECT * FROM v_roads -- comment",
    "",
    "COPY roads TO '/tmp/x'",
    "SELECT * INTO newt FROM v_roads",
    "WITH x AS (DELETE FROM roads RETURNING *) SELECT * FROM x",
])
def test_rejects(sql):
    with pytest.raises(GuardError):
        check_sql(sql)


def test_accepts_view_and_adds_limit():
    q = check_sql("SELECT flooded_km2 FROM v_event_stats")
    assert "LIMIT 500" in q.sql


def test_lowers_big_limit():
    q = check_sql("SELECT name FROM v_settlements LIMIT 100000")
    assert "LIMIT 500" in q.sql


def test_keeps_small_limit():
    q = check_sql("SELECT name FROM v_settlements LIMIT 5")
    assert "LIMIT 5" in q.sql and "500" not in q.sql


def test_cte_and_join_over_views():
    q = check_sql("WITH a AS (SELECT * FROM v_settlements) SELECT a.name FROM a JOIN v_bridges b ON b.rank = 1")
    assert "v_bridges" in q.sql