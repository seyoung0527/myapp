from pathlib import Path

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


def test_new_db_file_gets_tables_without_init(tmp_path):
    conn = get_connection(tmp_path / "fresh.db")
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    conn.close()
    assert EXPECTED_TABLES <= {row["name"] for row in rows}


def test_data_dir_uses_temp_folder_on_vercel(monkeypatch):
    import tempfile

    from app.db import PROJECT_DIR, default_data_dir
    monkeypatch.setenv("VERCEL", "1")
    assert default_data_dir().parent == Path(tempfile.gettempdir())
    monkeypatch.delenv("VERCEL")
    assert default_data_dir() == PROJECT_DIR / "data"


def test_init_db_twice_is_safe(tmp_path):
    db_path = tmp_path / "test.db"
    init_db(db_path)
    init_db(db_path)
