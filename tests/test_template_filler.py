from datetime import date
from io import BytesIO

from openpyxl import load_workbook

from app import template_filler as tf
from tests.conftest import make_template_workbook

VALUES = {
    "fund_name": "테스트1호펀드", "base_date": date(2024, 12, 31), "lp_name": "소나무연금기금",
    "fund_total_commitment": 1000, "fund_contributed": 500, "fund_distributed": 100,
    "fund_nav": 1100, "fund_irr": None, "lp_commitment": 600, "lp_share": 0.6,
    "lp_contributed": 300, "lp_distributed": 60, "lp_nav": 660, "lp_irr": 0.1234,
}
MAPPINGS = [
    {"sheet_name": "요청자료", "cell_address": "B3", "field_key": "fund_name"},
    {"sheet_name": "요청자료", "cell_address": "B5", "field_key": "lp_commitment"},
    {"sheet_name": "요청자료", "cell_address": "B7", "field_key": "lp_irr"},
    {"sheet_name": "요청자료", "cell_address": "C8", "field_key": "fund_irr"},  # 병합된 칸
]


def template_file(tmp_path):
    path = tmp_path / "t.xlsx"
    path.write_bytes(make_template_workbook())
    return path


def test_fill_workbook_writes_values_and_marks_empty(tmp_path):
    content = tf.fill_workbook(template_file(tmp_path), MAPPINGS, VALUES)
    ws = load_workbook(BytesIO(content))["요청자료"]
    assert ws["B3"].value == "테스트1호펀드"
    assert ws["B5"].value == 600
    assert ws["B7"].value == 0.1234
    assert ws["A1"].value == "LP 요청자료"  # 원래 내용 유지
    assert ws["B8"].value is None
    assert ws["B8"].fill.fgColor.rgb.endswith("FFF4C2")  # 빈 칸은 노란색


def test_preview_summary_text(tmp_path):
    preview = tf.build_preview(template_file(tmp_path), MAPPINGS, VALUES)
    assert preview["summary"]["text"] == "연결된 칸 4개 중 3개 채움, 1개 비어 있음 (펀드 IRR: 계산 불가)"
    sheet = preview["sheets"][0]
    assert sheet["cells"]["B5"] == "600"
    assert sheet["cells"]["B7"] == "12.34%"
    assert sheet["status"]["C8"] == "empty"


def test_validate_mappings():
    assert tf.validate_mappings([], ["요청자료"]) == "연결된 칸이 없습니다. 최소 1개 이상 연결해 주세요."
    bad_sheet = [{"sheet_name": "없음", "cell_address": "A1", "field_key": "fund_name"}]
    assert "'없음' 시트" in tf.validate_mappings(bad_sheet, ["요청자료"])
    assert tf.validate_mappings(MAPPINGS, ["요청자료"]) is None


def test_make_file_name_replaces_bad_characters():
    name = tf.make_file_name("A/B펀드", "소나무연금기금", date(2024, 12, 31), "분기:양식")
    assert name == "A_B펀드_소나무연금기금_2024-12-31_분기_양식.xlsx"
