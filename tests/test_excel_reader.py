from datetime import date

from app.excel_reader import load_layout, parse_amount, parse_date, read_fund_file
from tests.conftest import DEFAULT_FLOWS, DEFAULT_OVERVIEW, make_fund_workbook

BASE = date(2024, 12, 31)


def read(content, name="펀드A.xlsx"):
    return read_fund_file(content, name, BASE, load_layout())


def test_reads_valid_file():
    result = read(make_fund_workbook())
    assert result.errors == []
    assert result.warnings == []
    fund = result.fund
    assert fund["fund_code"] == "F001"
    assert fund["total_commitment"] == 1_000_000_000
    assert len(fund["commitments"]) == 2
    assert len(fund["cash_flows"]) == 4
    assert fund["cash_flows"][0]["flow_type"] == "contribution"


def test_parse_values():
    assert parse_date("2024.03.31") == date(2024, 3, 31)
    assert parse_date("2024-3-1") == date(2024, 3, 1)
    assert parse_amount("1,234,567") == 1234567
    assert parse_amount(10.5) == 11


def test_non_excel_file_is_error():
    result = read(b"abc", "펀드A.csv")
    assert result.errors == ["펀드A.csv: 엑셀(.xlsx) 파일만 올릴 수 있습니다."]


def test_missing_sheet_is_error():
    result = read(make_fund_workbook(skip_sheet="LP약정"))
    assert result.fund is None
    assert "펀드A.xlsx: 'LP약정' 시트를 찾을 수 없습니다." in result.errors


def test_unreadable_amount_names_the_cell():
    flows = DEFAULT_FLOWS[:3] + [(date(2024, 6, 28), "은빛공제회", "분배", "사십")]
    result = read(make_fund_workbook(flows=flows))
    assert any("'현금흐름' 시트 D5 칸" in e and "금액" in e for e in result.errors)


def test_commitment_sum_mismatch_is_error():
    result = read(make_fund_workbook(commitments=[("소나무연금기금", 600_000_000), ("은빛공제회", 300_000_000)]))
    assert any("LP 약정액 합계" in e for e in result.errors)


def test_commitment_sum_within_one_won_is_ok():
    result = read(make_fund_workbook(commitments=[("소나무연금기금", 600_000_000), ("은빛공제회", 399_999_999)]))
    assert result.errors == []


def test_unknown_lp_in_cash_flow_is_error():
    flows = DEFAULT_FLOWS + [(date(2024, 1, 1), "없는LP", "출자", 1000)]
    result = read(make_fund_workbook(flows=flows))
    assert any("'없는LP'" in e and "'LP약정' 시트에 없습니다" in e for e in result.errors)


def test_flow_after_base_date_is_warning():
    flows = DEFAULT_FLOWS + [(date(2025, 3, 31), "소나무연금기금", "출자", 1000)]
    result = read(make_fund_workbook(flows=flows))
    assert result.errors == []
    assert result.fund is not None
    assert any("기준일(2024-12-31) 이후 현금흐름 1건" in w for w in result.warnings)


def test_wrong_flow_type_is_error():
    flows = DEFAULT_FLOWS[:3] + [(date(2024, 6, 28), "은빛공제회", "환매", 1000)]
    result = read(make_fund_workbook(flows=flows))
    assert any("'현금흐름' 시트 C5 칸" in e for e in result.errors)


def test_missing_overview_item_is_error():
    overview = [row for row in DEFAULT_OVERVIEW if row[0] != "기준일평가액"]
    result = read(make_fund_workbook(overview=overview))
    assert "펀드A.xlsx: '펀드개요' 시트에서 '기준일평가액' 항목을 찾을 수 없습니다." in result.errors
