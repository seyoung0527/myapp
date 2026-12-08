"""LP 양식 읽기(화면 표시용), 양식 채우기, 다운로드 파일 생성."""

import re
from datetime import date, datetime
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.cell.cell import MergedCell
from openpyxl.styles import PatternFill
from openpyxl.utils.cell import column_index_from_string, coordinate_from_string

# 양식 칸에 연결할 수 있는 데이터 항목 (PRD 기능 ②)
# (그룹 이름, [(항목 키, 화면 이름), ...])
FIELD_GROUPS = [
    ("공통", [
        ("fund_name", "펀드명"),
        ("base_date", "기준일"),
        ("lp_name", "LP명"),
    ]),
    ("펀드 전체", [
        ("fund_total_commitment", "펀드 약정총액"),
        ("fund_contributed", "펀드 누적 출자액"),
        ("fund_distributed", "펀드 누적 분배액"),
        ("fund_nav", "펀드 기준일 평가액"),
        ("fund_irr", "펀드 IRR"),
    ]),
    ("LP별", [
        ("lp_commitment", "LP 약정액"),
        ("lp_share", "LP 지분율"),
        ("lp_contributed", "LP 누적 출자액"),
        ("lp_distributed", "LP 누적 분배액"),
        ("lp_nav", "LP 기준일 평가액"),
        ("lp_irr", "LP IRR"),
    ]),
]
FIELD_LABELS = {key: label for _, fields in FIELD_GROUPS for key, label in fields}
RATE_FIELDS = {"fund_irr", "lp_irr", "lp_share"}
IRR_FIELDS = {"fund_irr", "lp_irr"}

GRID_MAX_ROWS = 200
GRID_MAX_COLS = 40
EMPTY_FILL = PatternFill(fill_type="solid", fgColor="FFF4C2")
CELL_ADDRESS_PATTERN = re.compile(r"^[A-Z]{1,3}[1-9][0-9]{0,6}$")


# ---------- 화면 표시 ----------

def display_text(value) -> str:
    """엑셀 칸 값을 화면에 보일 글자로 바꾼다."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time() == datetime.min.time() else value.isoformat(" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def format_field_value(key: str, value) -> str:
    """연결 항목 값을 화면용 글자로 바꾼다. (금액 콤마, 비율 %)"""
    if value is None:
        return ""
    if key in RATE_FIELDS:
        return f"{value * 100:.2f}%"
    if isinstance(value, int):
        return f"{value:,}"
    return display_text(value)


def read_sheet_grid(ws) -> dict:
    max_row = min(max(ws.max_row, 1), GRID_MAX_ROWS)
    max_col = min(max(ws.max_column, 1), GRID_MAX_COLS)
    cells = {}
    for row in ws.iter_rows(min_row=1, max_row=max_row, max_col=max_col):
        for cell in row:
            text = display_text(cell.value)
            if text:
                cells[cell.coordinate] = text
    return {"name": ws.title, "max_row": max_row, "max_col": max_col, "cells": cells}


def read_template_grid(path: Path) -> list[dict]:
    """양식 파일을 시트별 표 데이터로 읽는다."""
    wb = load_workbook(path)
    return [read_sheet_grid(ws) for ws in wb.worksheets]


def check_template_file(path: Path) -> str | None:
    """양식 파일을 열 수 있는지 확인한다. 문제가 있으면 오류 문구."""
    try:
        load_workbook(path)
    except Exception:
        return f"{path.name}: 엑셀 파일을 열 수 없습니다. 파일이 손상되었는지 확인해 주세요."
    return None


# ---------- 연결 정보 검증 ----------

def validate_mappings(mappings: list[dict], sheet_names: list[str]) -> str | None:
    if not mappings:
        return "연결된 칸이 없습니다. 최소 1개 이상 연결해 주세요."
    for m in mappings:
        if m["sheet_name"] not in sheet_names:
            return f"'{m['sheet_name']}' 시트를 양식에서 찾을 수 없습니다."
        if not CELL_ADDRESS_PATTERN.match(m["cell_address"]):
            return f"'{m['sheet_name']}' 시트의 칸 주소 '{m['cell_address']}'가 올바르지 않습니다."
        if m["field_key"] not in FIELD_LABELS:
            return f"'{m['sheet_name']}' 시트 {m['cell_address']} 칸의 데이터 항목이 올바르지 않습니다."
    return None


# ---------- 값 만들기 ----------

def build_field_values(fund_name: str, lp_name: str, base_date: date,
                       fund_metrics: dict, lp_metrics: dict) -> dict:
    """데이터 항목 키별 값. 계산할 수 없는 값은 None."""
    return {
        "fund_name": fund_name,
        "base_date": base_date,
        "lp_name": lp_name,
        "fund_total_commitment": fund_metrics["total_commitment"],
        "fund_contributed": fund_metrics["contributed"],
        "fund_distributed": fund_metrics["distributed"],
        "fund_nav": fund_metrics["nav"],
        "fund_irr": fund_metrics["irr"],
        "lp_commitment": lp_metrics["commitment"],
        "lp_share": lp_metrics["share"],
        "lp_contributed": lp_metrics["contributed"],
        "lp_distributed": lp_metrics["distributed"],
        "lp_nav": lp_metrics["nav"],
        "lp_irr": lp_metrics["irr"],
    }


def empty_reason(key: str) -> str:
    return f"{FIELD_LABELS[key]}: {'계산 불가' if key in IRR_FIELDS else '값 없음'}"


def summarize(mappings: list[dict], values: dict) -> dict:
    empty_keys = [m["field_key"] for m in mappings if values.get(m["field_key"]) is None]
    filled = len(mappings) - len(empty_keys)
    text = f"연결된 칸 {len(mappings)}개 중 {filled}개 채움"
    if empty_keys:
        reasons = ", ".join(dict.fromkeys(empty_reason(k) for k in empty_keys))
        text += f", {len(empty_keys)}개 비어 있음 ({reasons})"
    return {"filled": filled, "empty": len(empty_keys), "text": text}


# ---------- 미리보기 ----------

def build_preview(template_path: Path, mappings: list[dict], values: dict) -> dict:
    """양식 표에 채울 값을 덮어쓴 화면용 데이터."""
    sheets = read_template_grid(template_path)
    by_name = {s["name"]: s for s in sheets}
    for sheet in sheets:
        sheet["status"] = {}
    for m in mappings:
        sheet = by_name[m["sheet_name"]]
        value = values.get(m["field_key"])
        sheet["cells"][m["cell_address"]] = format_field_value(m["field_key"], value)
        sheet["status"][m["cell_address"]] = "empty" if value is None else "filled"
        grow_grid(sheet, m["cell_address"])
    return {"sheets": sheets, "summary": summarize(mappings, values)}


def grow_grid(sheet: dict, address: str) -> None:
    """연결된 칸이 표시 범위 밖이면 범위를 넓힌다."""
    letters, row = coordinate_from_string(address)
    sheet["max_row"] = max(sheet["max_row"], row)
    sheet["max_col"] = max(sheet["max_col"], column_index_from_string(letters))


# ---------- 엑셀 채우기 ----------

def writable_cell(ws, address: str):
    """병합된 칸이면 병합 범위의 왼쪽 위 칸을 돌려준다."""
    cell = ws[address]
    if not isinstance(cell, MergedCell):
        return cell
    for merged in ws.merged_cells.ranges:
        if address in merged:
            return ws.cell(row=merged.min_row, column=merged.min_col)
    return cell


def fill_workbook(template_path: Path, mappings: list[dict], values: dict) -> bytes:
    """양식 파일을 복사해 연결된 칸에 값을 넣는다. 빈 칸은 노란색으로 표시한다."""
    wb = load_workbook(template_path)
    for m in mappings:
        cell = writable_cell(wb[m["sheet_name"]], m["cell_address"])
        value = values.get(m["field_key"])
        cell.value = value
        if value is None:
            cell.fill = EMPTY_FILL
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def make_file_name(fund_name: str, lp_name: str, base_date: date, template_name: str) -> str:
    """{펀드명}_{LP명}_{기준일}_{양식이름}.xlsx — 파일 이름에 못 쓰는 글자는 _로 바꾼다."""
    parts = [fund_name, lp_name, base_date.isoformat(), template_name]
    safe = [re.sub(r'[\\/:*?"<>|]', "_", p).strip() for p in parts]
    return "_".join(safe) + ".xlsx"
