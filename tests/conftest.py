from datetime import date
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app import db
from app.main import app

DEFAULT_OVERVIEW = [
    ("펀드코드", "F001"),
    ("펀드명", "테스트1호펀드"),
    ("설정일", date(2023, 1, 2)),
    ("만기일", date(2031, 1, 1)),
    ("약정총액", 1_000_000_000),
    ("기준일평가액", 1_100_000_000),
]
DEFAULT_COMMITMENTS = [("소나무연금기금", 600_000_000), ("은빛공제회", 400_000_000)]
DEFAULT_FLOWS = [
    (date(2023, 1, 2), "소나무연금기금", "출자", 300_000_000),
    (date(2023, 1, 2), "은빛공제회", "출자", 200_000_000),
    (date(2024, 6, 28), "소나무연금기금", "분배", 60_000_000),
    (date(2024, 6, 28), "은빛공제회", "분배", 40_000_000),
]


def make_fund_workbook(overview=None, commitments=None, flows=None, skip_sheet=None) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    sheets = {
        "펀드개요": [list(row) for row in (overview or DEFAULT_OVERVIEW)],
        "LP약정": [["LP명", "약정액"]] + [list(r) for r in (commitments or DEFAULT_COMMITMENTS)],
        "현금흐름": [["일자", "LP명", "구분", "금액"]] + [list(r) for r in (flows or DEFAULT_FLOWS)],
    }
    for name, rows in sheets.items():
        if name == skip_sheet:
            continue
        ws = wb.create_sheet(name)
        for row in rows:
            ws.append(row)
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def make_template_workbook() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "요청자료"
    ws["A1"] = "LP 요청자료"
    for row, label in enumerate(["펀드명", "기준일", "LP 약정액", "LP 누적 출자액", "LP IRR"], start=3):
        ws.cell(row=row, column=1, value=label)
    ws.merge_cells("B8:C8")
    ws["A8"] = "펀드 IRR"
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    """실제 data 폴더 대신 테스트마다 새 임시 폴더(빈 DB)를 쓴다."""
    monkeypatch.setattr(db, "DATA_DIR", tmp_path)
    db.init_db()
    return tmp_path


@pytest.fixture(scope="session")
def session_client(tmp_path_factory):
    # 이 PC에서는 테스트마다 TestClient를 새로 열면 Windows 소켓 오류(WinError 10014)가
    # 가끔 나므로, 전체 테스트에서 하나만 열어 같이 쓴다.
    original = db.DATA_DIR
    db.DATA_DIR = tmp_path_factory.mktemp("startup")
    with TestClient(app) as test_client:
        db.DATA_DIR = original
        yield test_client


@pytest.fixture
def client(session_client, data_dir):
    return session_client
