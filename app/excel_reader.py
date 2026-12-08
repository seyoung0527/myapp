"""펀드 엑셀 읽기·검증. 시트·열 이름은 config/fund_excel_layout.json에서 읽는다."""

import json
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

LAYOUT_PATH = Path(__file__).resolve().parent.parent / "config" / "fund_excel_layout.json"


class CellValueError(ValueError):
    """칸 값을 날짜·금액으로 읽을 수 없을 때."""


@dataclass
class FundReadResult:
    file_name: str
    fund: dict | None = None
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def load_layout(path: Path = LAYOUT_PATH) -> dict:
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


# ---------- 값 변환 ----------

def is_blank(value) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def parse_date(value) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip().replace(".", "-").replace("/", "-")
        try:
            return datetime.strptime(text, "%Y-%m-%d").date()
        except ValueError:
            pass
    raise CellValueError("날짜")


def parse_amount(value) -> int:
    if isinstance(value, bool):
        raise CellValueError("금액")
    if isinstance(value, (int, float)):
        text = str(value)
    elif isinstance(value, str):
        text = value.replace(",", "").replace(" ", "")
    else:
        raise CellValueError("금액")
    try:
        return int(Decimal(text).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    except InvalidOperation:
        raise CellValueError("금액") from None


def parse_text(value) -> str:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


# ---------- 메시지 ----------

def cell_message(file_name: str, sheet: str, cell: str, text: str) -> str:
    return f"{file_name}: '{sheet}' 시트 {cell} 칸{text}"


def unreadable_message(file_name, sheet, cell, kind) -> str:
    return cell_message(file_name, sheet, cell, f"의 값을 {kind}(으)로 읽을 수 없습니다.")


# ---------- 펀드개요 시트 ----------

OVERVIEW_PARSERS = {
    "fund_code": ("text", True),
    "fund_name": ("text", True),
    "setup_date": ("date", False),
    "maturity_date": ("date", False),
    "total_commitment": ("amount", True),
    "nav": ("amount", True),
}


def find_label_rows(ws, label_column: str) -> dict:
    rows = {}
    for cell in ws[label_column]:
        if isinstance(cell.value, str) and cell.value.strip():
            rows.setdefault(cell.value.strip(), cell.row)
    return rows


def parse_typed(kind: str, value):
    if kind == "date":
        return parse_date(value)
    if kind == "amount":
        return parse_amount(value)
    return parse_text(value)


def read_overview(ws, cfg: dict, result: FundReadResult) -> dict:
    sheet = cfg["sheet_name"]
    label_rows = find_label_rows(ws, cfg["label_column"])
    overview = {}
    for key, label in cfg["labels"].items():
        if label not in label_rows:
            result.errors.append(f"{result.file_name}: '{sheet}' 시트에서 '{label}' 항목을 찾을 수 없습니다.")
            continue
        cell = f"{cfg['value_column']}{label_rows[label]}"
        kind, required = OVERVIEW_PARSERS[key]
        value = ws[cell].value
        if is_blank(value):
            if required:
                result.errors.append(cell_message(result.file_name, sheet, cell, f"('{label}')이 비어 있습니다."))
            overview[key] = None
            continue
        try:
            overview[key] = parse_typed(kind, value)
        except CellValueError as e:
            result.errors.append(unreadable_message(result.file_name, sheet, cell, str(e)))
    return overview


# ---------- 표 형태 시트 (LP약정, 현금흐름) ----------

def find_columns(ws, cfg: dict, result: FundReadResult) -> dict | None:
    header_row = cfg["header_row"]
    headers = {}
    for cell in ws[header_row]:
        if isinstance(cell.value, str) and cell.value.strip():
            headers.setdefault(cell.value.strip(), cell.column)
    columns = {}
    for key, name in cfg["columns"].items():
        if name not in headers:
            result.errors.append(
                f"{result.file_name}: '{cfg['sheet_name']}' 시트의 '{name}' 열을 찾을 수 없습니다.")
        else:
            columns[key] = headers[name]
    return columns if len(columns) == len(cfg["columns"]) else None


def iter_data_rows(ws, cfg: dict, columns: dict):
    """빈 행은 건너뛰고 (행 번호, {키: (칸 주소, 값)})를 돌려준다."""
    for row in range(cfg["header_row"] + 1, ws.max_row + 1):
        cells = {}
        for key, col in columns.items():
            address = f"{get_column_letter(col)}{row}"
            cells[key] = (address, ws[address].value)
        if all(is_blank(value) for _, value in cells.values()):
            continue
        yield row, cells


def read_required(cells: dict, key: str, kind: str, sheet: str, result: FundReadResult):
    address, value = cells[key]
    if is_blank(value):
        result.errors.append(cell_message(result.file_name, sheet, address, "이 비어 있습니다."))
        return None
    try:
        return parse_typed(kind, value)
    except CellValueError as e:
        result.errors.append(unreadable_message(result.file_name, sheet, address, str(e)))
        return None


def read_commitments(ws, cfg: dict, result: FundReadResult) -> list[dict]:
    columns = find_columns(ws, cfg, result)
    if columns is None:
        return []
    sheet = cfg["sheet_name"]
    commitments, seen = [], set()
    for _row, cells in iter_data_rows(ws, cfg, columns):
        lp_name = read_required(cells, "lp_name", "text", sheet, result)
        amount = read_required(cells, "commitment", "amount", sheet, result)
        if lp_name is None or amount is None:
            continue
        if lp_name in seen:
            result.errors.append(cell_message(
                result.file_name, sheet, cells["lp_name"][0], f"의 LP명 '{lp_name}'이 중복되었습니다."))
            continue
        seen.add(lp_name)
        commitments.append({"lp_name": lp_name, "commitment": amount})
    return commitments


def read_flow_type(cells: dict, cfg: dict, result: FundReadResult):
    labels = cfg["flow_type_labels"]
    address, value = cells["flow_type"]
    text = parse_text(value) if not is_blank(value) else ""
    for key, label in labels.items():
        if text == label:
            return key
    allowed = "/".join(labels.values())
    result.errors.append(cell_message(
        result.file_name, cfg["sheet_name"], address, f"의 구분은 '{allowed}' 중 하나여야 합니다."))
    return None


def read_cash_flows(ws, cfg: dict, result: FundReadResult) -> list[dict]:
    columns = find_columns(ws, cfg, result)
    if columns is None:
        return []
    sheet = cfg["sheet_name"]
    flows = []
    for _row, cells in iter_data_rows(ws, cfg, columns):
        flow = {
            "flow_date": read_required(cells, "flow_date", "date", sheet, result),
            "lp_name": read_required(cells, "lp_name", "text", sheet, result),
            "flow_type": read_flow_type(cells, cfg, result),
            "amount": read_required(cells, "amount", "amount", sheet, result),
            "cell": cells["lp_name"][0],
        }
        if flow["amount"] is not None and flow["amount"] < 0:
            result.errors.append(cell_message(
                result.file_name, sheet, cells["amount"][0], "의 금액은 양수로 적어야 합니다."))
            continue
        if None not in flow.values():
            flows.append(flow)
    return flows


# ---------- 교차 검증 ----------

def check_commitment_total(fund: dict, layout: dict, result: FundReadResult) -> None:
    total = sum(c["commitment"] for c in fund["commitments"])
    diff = abs(total - fund["total_commitment"])
    if diff > layout.get("commitment_tolerance_won", 1):
        sheet = layout["commitment_sheet"]["sheet_name"]
        result.errors.append(
            f"{result.file_name}: '{sheet}' 시트의 LP 약정액 합계({total:,}원)가 "
            f"펀드 약정총액({fund['total_commitment']:,}원)과 다릅니다.")


def check_flow_lps(fund: dict, layout: dict, result: FundReadResult) -> None:
    lp_names = {c["lp_name"] for c in fund["commitments"]}
    flow_sheet = layout["cash_flow_sheet"]["sheet_name"]
    commit_sheet = layout["commitment_sheet"]["sheet_name"]
    for flow in fund["cash_flows"]:
        if flow["lp_name"] not in lp_names:
            result.errors.append(cell_message(
                result.file_name, flow_sheet, flow["cell"],
                f"의 LP명 '{flow['lp_name']}'이 '{commit_sheet}' 시트에 없습니다."))


def check_future_flows(fund: dict, base_date: date, layout: dict, result: FundReadResult) -> None:
    count = sum(1 for f in fund["cash_flows"] if f["flow_date"] > base_date)
    if count:
        sheet = layout["cash_flow_sheet"]["sheet_name"]
        result.warnings.append(
            f"{result.file_name}: '{sheet}' 시트에 기준일({base_date.isoformat()}) 이후 "
            f"현금흐름 {count}건이 있어 계산에서 제외합니다.")


# ---------- 전체 ----------

def open_workbook(content: bytes, result: FundReadResult):
    if not result.file_name.lower().endswith(".xlsx"):
        result.errors.append(f"{result.file_name}: 엑셀(.xlsx) 파일만 올릴 수 있습니다.")
        return None
    try:
        return load_workbook(BytesIO(content), data_only=True)
    except Exception:
        result.errors.append(f"{result.file_name}: 엑셀 파일을 열 수 없습니다. 파일이 손상되었는지 확인해 주세요.")
        return None


def check_sheets(wb, layout: dict, result: FundReadResult) -> bool:
    for key in ("overview_sheet", "commitment_sheet", "cash_flow_sheet"):
        name = layout[key]["sheet_name"]
        if name not in wb.sheetnames:
            result.errors.append(f"{result.file_name}: '{name}' 시트를 찾을 수 없습니다.")
    return not result.errors


def read_fund_file(content: bytes, file_name: str, base_date: date, layout: dict) -> FundReadResult:
    """펀드 엑셀 한 개를 읽고 검증한다. 오류가 있으면 result.fund는 None."""
    result = FundReadResult(file_name=file_name)
    wb = open_workbook(content, result)
    if wb is None or not check_sheets(wb, layout, result):
        return result
    fund = read_overview(wb[layout["overview_sheet"]["sheet_name"]], layout["overview_sheet"], result)
    fund["commitments"] = read_commitments(
        wb[layout["commitment_sheet"]["sheet_name"]], layout["commitment_sheet"], result)
    fund["cash_flows"] = read_cash_flows(
        wb[layout["cash_flow_sheet"]["sheet_name"]], layout["cash_flow_sheet"], result)
    if result.errors:
        return result
    check_commitment_total(fund, layout, result)
    check_flow_lps(fund, layout, result)
    check_future_flows(fund, base_date, layout, result)
    if not result.errors:
        result.fund = fund
    return result
