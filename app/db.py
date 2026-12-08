"""DB 연결, 테이블 생성, 저장·조회. 표준 sqlite3만 사용한다."""

import json
import os
import sqlite3
import tempfile
from datetime import date
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent


def default_data_dir() -> Path:
    """데이터 폴더. Vercel(서버리스)은 임시 폴더(/tmp)에만 쓸 수 있어 그곳을 쓴다.
    Vercel의 임시 폴더는 서버가 다시 켜지면 비워지므로 데이터가 오래 남지 않는다."""
    if os.environ.get("VERCEL"):
        return Path(tempfile.gettempdir()) / "lp-app-data"
    return PROJECT_DIR / "data"


DATA_DIR = default_data_dir()  # 테스트에서 임시 폴더로 바꿔 쓸 수 있다.


def get_db_path() -> Path:
    return DATA_DIR / "app.db"


def get_templates_dir() -> Path:
    """등록한 LP 양식 파일을 보관하는 폴더."""
    path = DATA_DIR / "templates"
    path.mkdir(parents=True, exist_ok=True)
    return path

# 금액은 모두 원 단위 정수(INTEGER), 날짜는 'YYYY-MM-DD' 문자열로 저장한다.
SCHEMA = """
CREATE TABLE IF NOT EXISTS funds (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    fund_code   TEXT NOT NULL UNIQUE,
    fund_name   TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS lps (
    id    INTEGER PRIMARY KEY AUTOINCREMENT,
    name  TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS snapshots (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    fund_id           INTEGER NOT NULL REFERENCES funds(id) ON DELETE CASCADE,
    base_date         TEXT NOT NULL,
    setup_date        TEXT,
    maturity_date     TEXT,
    total_commitment  INTEGER NOT NULL,
    nav               INTEGER NOT NULL,
    status            TEXT NOT NULL DEFAULT 'ok',
    warnings          TEXT,
    source_file_name  TEXT,
    uploaded_at       TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    UNIQUE (fund_id, base_date)
);

CREATE TABLE IF NOT EXISTS lp_commitments (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id  INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    lp_id        INTEGER NOT NULL REFERENCES lps(id),
    commitment   INTEGER NOT NULL,
    UNIQUE (snapshot_id, lp_id)
);

CREATE TABLE IF NOT EXISTS cash_flows (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id  INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    lp_id        INTEGER NOT NULL REFERENCES lps(id),
    flow_date    TEXT NOT NULL,
    flow_type    TEXT NOT NULL CHECK (flow_type IN ('contribution', 'distribution')),
    amount       INTEGER NOT NULL CHECK (amount >= 0)
);

CREATE TABLE IF NOT EXISTS templates (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    lp_id       INTEGER REFERENCES lps(id),
    file_path   TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS template_mappings (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    template_id   INTEGER NOT NULL REFERENCES templates(id) ON DELETE CASCADE,
    sheet_name    TEXT NOT NULL,
    cell_address  TEXT NOT NULL,
    field_key     TEXT NOT NULL,
    UNIQUE (template_id, sheet_name, cell_address)
);

CREATE TABLE IF NOT EXISTS history (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at     TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    fund_id        INTEGER,
    lp_id          INTEGER,
    template_id    INTEGER,
    fund_name      TEXT NOT NULL,
    lp_name        TEXT NOT NULL,
    base_date      TEXT NOT NULL,
    template_name  TEXT NOT NULL,
    file_name      TEXT NOT NULL
);
"""


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    """DB에 연결한다. 행을 이름으로 꺼낼 수 있게 하고 외래키 검사를 켠다."""
    db_path = db_path or get_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    is_new = not db_path.exists()
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if is_new:
        # 새 DB 파일이면 바로 테이블을 만든다 (Vercel에서 임시 폴더가 비워진 경우 등).
        conn.executescript(SCHEMA)
    return conn


def init_db(db_path: Path | None = None) -> None:
    """테이블이 없으면 만든다. 이미 있으면 그대로 둔다."""
    conn = get_connection(db_path)
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()


def rows_to_dicts(rows) -> list[dict]:
    return [dict(row) for row in rows]


# ---------- 펀드·LP·스냅샷 ----------

def upsert_fund(conn, fund_code: str, fund_name: str) -> int:
    row = conn.execute("SELECT id FROM funds WHERE fund_code = ?", (fund_code,)).fetchone()
    if row:
        conn.execute("UPDATE funds SET fund_name = ? WHERE id = ?", (fund_name, row["id"]))
        return row["id"]
    return conn.execute(
        "INSERT INTO funds (fund_code, fund_name) VALUES (?, ?)", (fund_code, fund_name)).lastrowid


def get_or_create_lp(conn, name: str) -> int:
    row = conn.execute("SELECT id FROM lps WHERE name = ?", (name,)).fetchone()
    if row:
        return row["id"]
    return conn.execute("INSERT INTO lps (name) VALUES (?)", (name,)).lastrowid


def snapshot_exists(conn, fund_code: str, base_date: str) -> bool:
    row = conn.execute(
        """SELECT 1 FROM snapshots s JOIN funds f ON f.id = s.fund_id
           WHERE f.fund_code = ? AND s.base_date = ?""", (fund_code, base_date)).fetchone()
    return row is not None


def insert_snapshot_rows(conn, snapshot_id: int, fund: dict) -> None:
    for c in fund["commitments"]:
        conn.execute(
            "INSERT INTO lp_commitments (snapshot_id, lp_id, commitment) VALUES (?, ?, ?)",
            (snapshot_id, get_or_create_lp(conn, c["lp_name"]), c["commitment"]))
    for f in fund["cash_flows"]:
        conn.execute(
            """INSERT INTO cash_flows (snapshot_id, lp_id, flow_date, flow_type, amount)
               VALUES (?, ?, ?, ?, ?)""",
            (snapshot_id, get_or_create_lp(conn, f["lp_name"]), f["flow_date"].isoformat(),
             f["flow_type"], f["amount"]))


def save_snapshot(conn, fund: dict, base_date: str, warnings: list[str], file_name: str) -> int:
    """펀드 데이터를 저장한다. 같은 펀드·기준일 데이터가 있으면 지우고 새로 넣는다."""
    with conn:
        fund_id = upsert_fund(conn, fund["fund_code"], fund["fund_name"])
        conn.execute("DELETE FROM snapshots WHERE fund_id = ? AND base_date = ?", (fund_id, base_date))
        snapshot_id = conn.execute(
            """INSERT INTO snapshots (fund_id, base_date, setup_date, maturity_date,
                   total_commitment, nav, status, warnings, source_file_name)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (fund_id, base_date, iso_or_none(fund.get("setup_date")),
             iso_or_none(fund.get("maturity_date")), fund["total_commitment"], fund["nav"],
             "warning" if warnings else "ok", json.dumps(warnings, ensure_ascii=False), file_name),
        ).lastrowid
        insert_snapshot_rows(conn, snapshot_id, fund)
    return snapshot_id


def iso_or_none(value: date | None) -> str | None:
    return value.isoformat() if value else None


def list_funds(conn) -> list[dict]:
    """펀드별 최근 기준일과 그 기준일의 상태."""
    return rows_to_dicts(conn.execute(
        """SELECT f.id, f.fund_name AS name, s.base_date AS latest_base_date, s.status
           FROM funds f
           JOIN snapshots s ON s.fund_id = f.id
           WHERE s.base_date = (SELECT MAX(base_date) FROM snapshots WHERE fund_id = f.id)
           ORDER BY f.fund_name"""))


def list_snapshot_dates(conn, fund_id: int) -> list[str]:
    rows = conn.execute(
        "SELECT base_date FROM snapshots WHERE fund_id = ? ORDER BY base_date DESC", (fund_id,))
    return [row["base_date"] for row in rows]


def list_fund_lps(conn, fund_id: int) -> list[dict]:
    return rows_to_dicts(conn.execute(
        """SELECT DISTINCT l.id, l.name FROM lps l
           JOIN lp_commitments c ON c.lp_id = l.id
           JOIN snapshots s ON s.id = c.snapshot_id
           WHERE s.fund_id = ? ORDER BY l.name""", (fund_id,)))


def list_lps(conn) -> list[dict]:
    return rows_to_dicts(conn.execute("SELECT id, name FROM lps ORDER BY name"))


def get_lp(conn, lp_id: int) -> dict | None:
    row = conn.execute("SELECT id, name FROM lps WHERE id = ?", (lp_id,)).fetchone()
    return dict(row) if row else None


def load_snapshot(conn, fund_id: int, base_date: str) -> dict | None:
    """계산에 필요한 형태로 스냅샷을 읽는다. 날짜는 date 객체로 바꾼다."""
    row = conn.execute(
        """SELECT s.id, s.total_commitment, s.nav, s.warnings, f.fund_name
           FROM snapshots s JOIN funds f ON f.id = s.fund_id
           WHERE s.fund_id = ? AND s.base_date = ?""", (fund_id, base_date)).fetchone()
    if row is None:
        return None
    commitments = conn.execute(
        """SELECT l.name AS lp_name, c.commitment FROM lp_commitments c
           JOIN lps l ON l.id = c.lp_id WHERE c.snapshot_id = ? ORDER BY c.id""", (row["id"],))
    flows = conn.execute(
        """SELECT l.name AS lp_name, cf.flow_date, cf.flow_type, cf.amount FROM cash_flows cf
           JOIN lps l ON l.id = cf.lp_id WHERE cf.snapshot_id = ? ORDER BY cf.flow_date""",
        (row["id"],))
    return {
        "fund_name": row["fund_name"],
        "base_date": date.fromisoformat(base_date),
        "total_commitment": row["total_commitment"],
        "nav": row["nav"],
        "warnings": json.loads(row["warnings"] or "[]"),
        "commitments": rows_to_dicts(commitments),
        "cash_flows": [{**dict(f), "flow_date": date.fromisoformat(f["flow_date"])} for f in flows],
    }


# ---------- 양식 ----------

def list_templates(conn) -> list[dict]:
    return rows_to_dicts(conn.execute(
        """SELECT t.id, t.name, t.lp_id, l.name AS lp_name, substr(t.created_at, 1, 10) AS created_at,
                  (SELECT COUNT(*) FROM template_mappings m WHERE m.template_id = t.id) AS mapping_count
           FROM templates t LEFT JOIN lps l ON l.id = t.lp_id
           ORDER BY t.name"""))


def get_template(conn, template_id: int) -> dict | None:
    row = conn.execute("SELECT id, name, lp_id, file_path FROM templates WHERE id = ?",
                       (template_id,)).fetchone()
    if row is None:
        return None
    mappings = conn.execute(
        """SELECT sheet_name, cell_address, field_key FROM template_mappings
           WHERE template_id = ? ORDER BY id""", (template_id,))
    return {**dict(row), "mappings": rows_to_dicts(mappings)}


def replace_mappings(conn, template_id: int, mappings: list[dict]) -> None:
    conn.execute("DELETE FROM template_mappings WHERE template_id = ?", (template_id,))
    for m in mappings:
        conn.execute(
            """INSERT INTO template_mappings (template_id, sheet_name, cell_address, field_key)
               VALUES (?, ?, ?, ?)""", (template_id, m["sheet_name"], m["cell_address"], m["field_key"]))


def create_template(conn, name: str, lp_id: int | None, file_path: str, mappings: list[dict]) -> int:
    with conn:
        template_id = conn.execute(
            "INSERT INTO templates (name, lp_id, file_path) VALUES (?, ?, ?)",
            (name, lp_id, file_path)).lastrowid
        replace_mappings(conn, template_id, mappings)
    return template_id


def update_template(conn, template_id: int, name: str, lp_id: int | None, mappings: list[dict]) -> None:
    with conn:
        conn.execute(
            """UPDATE templates SET name = ?, lp_id = ?, updated_at = datetime('now', 'localtime')
               WHERE id = ?""", (name, lp_id, template_id))
        replace_mappings(conn, template_id, mappings)


def delete_template(conn, template_id: int) -> None:
    with conn:
        conn.execute("DELETE FROM templates WHERE id = ?", (template_id,))


# ---------- 이력 ----------

def add_history(conn, record: dict) -> None:
    with conn:
        conn.execute(
            """INSERT INTO history (fund_id, lp_id, template_id, fund_name, lp_name,
                   base_date, template_name, file_name)
               VALUES (:fund_id, :lp_id, :template_id, :fund_name, :lp_name,
                   :base_date, :template_name, :file_name)""", record)


def list_history(conn) -> list[dict]:
    return rows_to_dicts(conn.execute(
        """SELECT id, created_at, fund_id, lp_id, template_id, fund_name, lp_name,
                  base_date, template_name, file_name
           FROM history ORDER BY created_at DESC, id DESC"""))
