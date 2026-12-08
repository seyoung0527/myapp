from app.db import get_connection, init_db

EXPECTED_TABLES = {
    "funds", "lps", "snapshots", "lp_commitments",
    "cash_flows", "templates", "template_mappings", "history",
}


def test_init_db_creates_all_tables(tmp_path):
    db_path = tmp_path / "test.db"
    init_db(db_path)
    conn = get_connection(db_path)
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    conn.close()
    assert EXPECTED_TABLES <= {row["name"] for row in rows}


def test_init_db_twice_is_safe(tmp_path):
    db_path = tmp_path / "test.db"
    init_db(db_path)
    init_db(db_path)
