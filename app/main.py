"""앱 시작점, 라우팅. 실행: uvicorn app.main:app --host 127.0.0.1 --port 8000"""

import re
import uuid
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from urllib.parse import quote

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from app import calculator, db, excel_reader, template_filler

APP_DIR = Path(__file__).resolve().parent
APP_TITLE = "LP 요청자료 자동 작성기"

MENU = [
    {"key": "data", "label": "데이터 관리", "url": "/data"},
    {"key": "forms", "label": "양식 관리", "url": "/forms"},
    {"key": "generate", "label": "자료 생성", "url": "/generate"},
]


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    yield


app = FastAPI(title=APP_TITLE, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")
templates = Jinja2Templates(directory=APP_DIR / "templates")


@app.exception_handler(Exception)
async def unexpected_error(_request: Request, error: Exception):
    """예상하지 못한 오류도 한국어 문구로 화면에 알린다."""
    return JSONResponse(status_code=500,
                        content={"detail": f"처리 중 예상하지 못한 오류가 발생했습니다. ({type(error).__name__}: {error})"})


def get_db():
    conn = db.get_connection()
    try:
        yield conn
    finally:
        conn.close()


def fail(status: int, message: str):
    raise HTTPException(status_code=status, detail=message)


def parse_base_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        fail(400, "기준일을 올바르게 선택해 주세요.")


# ====================== 화면 ======================

def render_page(request: Request, template_name: str, active_menu: str, **context):
    """공통 레이아웃 값(앱 이름, 메뉴)을 넣어 화면을 그린다."""
    page_title = next(item["label"] for item in MENU if item["key"] == active_menu)
    base_context = {"app_title": APP_TITLE, "menu": MENU, "active_menu": active_menu,
                    "page_title": page_title}
    return templates.TemplateResponse(request, template_name, {**base_context, **context})


@app.get("/")
def index():
    return RedirectResponse(url="/data")


@app.get("/data", response_class=HTMLResponse)
def data_page(request: Request, conn=Depends(get_db)):
    return render_page(request, "data.html", "data", funds=db.list_funds(conn))


@app.get("/forms", response_class=HTMLResponse)
def forms_page(request: Request, conn=Depends(get_db)):
    return render_page(request, "forms.html", "forms", forms=db.list_templates(conn),
                       lps=db.list_lps(conn), field_groups=template_filler.FIELD_GROUPS)


@app.get("/generate", response_class=HTMLResponse)
def generate_page(request: Request, conn=Depends(get_db)):
    return render_page(request, "generate.html", "generate", funds=db.list_funds(conn),
                       forms=db.list_templates(conn), history=db.list_history(conn))


# ====================== 화면 A. 펀드 데이터 ======================

def process_fund_upload(conn, content: bytes, file_name: str, base_date: date,
                        overwrite: bool, layout: dict) -> dict:
    """파일 1개를 읽고 검증한 뒤 저장한다. 결과: saved / warning / error / exists."""
    result = excel_reader.read_fund_file(content, file_name, base_date, layout)
    fund_name = (result.fund or {}).get("fund_name", "")
    if result.errors:
        return {"file_name": file_name, "fund_name": fund_name, "status": "error",
                "messages": result.errors}
    if not overwrite and db.snapshot_exists(conn, result.fund["fund_code"], base_date.isoformat()):
        return {"file_name": file_name, "fund_name": fund_name, "status": "exists",
                "messages": ["이미 저장된 데이터가 있습니다."]}
    db.save_snapshot(conn, result.fund, base_date.isoformat(), result.warnings, file_name)
    return {"file_name": file_name, "fund_name": fund_name,
            "status": "warning" if result.warnings else "saved",
            "messages": result.warnings}


@app.post("/api/funds/upload")
async def upload_funds(base_date: str = Form(""), overwrite: bool = Form(False),
                       files: list[UploadFile] = File(...), conn=Depends(get_db)):
    base = parse_base_date(base_date)
    layout = excel_reader.load_layout()
    results = []
    for upload in files:
        content = await upload.read()
        results.append(process_fund_upload(conn, content, upload.filename, base, overwrite, layout))
    return {"results": results}


@app.get("/api/funds")
def api_list_funds(conn=Depends(get_db)):
    return db.list_funds(conn)


@app.get("/api/funds/{fund_id}/options")
def api_fund_options(fund_id: int, conn=Depends(get_db)):
    return {"lps": db.list_fund_lps(conn, fund_id), "base_dates": db.list_snapshot_dates(conn, fund_id)}


def load_snapshot_or_fail(conn, fund_id: int, base_date: str) -> dict:
    snapshot = db.load_snapshot(conn, fund_id, parse_base_date(base_date).isoformat())
    if snapshot is None:
        fail(404, "선택한 기준일의 펀드 데이터가 없습니다.")
    return snapshot


@app.get("/api/funds/{fund_id}/summary")
def api_fund_summary(fund_id: int, base_date: str, conn=Depends(get_db)):
    snapshot = load_snapshot_or_fail(conn, fund_id, base_date)
    return {
        "fund": calculator.calculate_fund_metrics(snapshot),
        "lps": calculator.calculate_all_lp_metrics(snapshot),
        "warnings": snapshot["warnings"],
    }


# ====================== 화면 B. 양식 ======================

UPLOAD_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")


class MappingIn(BaseModel):
    sheet_name: str
    cell_address: str
    field_key: str


class TemplateIn(BaseModel):
    name: str
    lp_id: int | None = None
    upload_id: str | None = None
    mappings: list[MappingIn]


def template_path(file_name: str) -> Path:
    return db.get_templates_dir() / file_name


def existing_template_path(template: dict) -> Path:
    """저장된 양식 파일 경로. 파일이 지워졌으면 어느 파일인지 알려 준다."""
    path = template_path(template["file_path"])
    if not path.exists():
        fail(404, f"'{template['name']}' 양식 파일(data/templates/{template['file_path']})을 찾을 수 없습니다. "
                  "양식을 삭제한 뒤 다시 등록해 주세요.")
    return path


@app.post("/api/forms/upload")
async def upload_form_file(file: UploadFile = File(...)):
    if not file.filename.lower().endswith(".xlsx"):
        fail(400, "엑셀(.xlsx) 파일만 올릴 수 있습니다.")
    upload_id = uuid.uuid4().hex
    path = template_path(f"{upload_id}.xlsx")
    path.write_bytes(await file.read())
    error = template_filler.check_template_file(path)
    if error:
        path.unlink(missing_ok=True)
        fail(400, error.replace(path.name, file.filename))
    return {"upload_id": upload_id, "sheets": template_filler.read_template_grid(path)}


@app.get("/api/forms")
def api_list_forms(conn=Depends(get_db)):
    return db.list_templates(conn)


def get_template_or_fail(conn, template_id: int) -> dict:
    template = db.get_template(conn, template_id)
    if template is None:
        fail(404, "양식을 찾을 수 없습니다. 삭제된 양식일 수 있습니다.")
    return template


@app.get("/api/forms/{template_id}")
def api_get_form(template_id: int, conn=Depends(get_db)):
    template = get_template_or_fail(conn, template_id)
    sheets = template_filler.read_template_grid(existing_template_path(template))
    return {**template, "sheets": sheets}


def validate_template_input(body: TemplateIn, path: Path) -> list[dict]:
    if not body.name.strip():
        fail(400, "양식 이름을 입력해 주세요.")
    mappings = [m.model_dump() for m in body.mappings]
    sheet_names = [s["name"] for s in template_filler.read_template_grid(path)]
    error = template_filler.validate_mappings(mappings, sheet_names)
    if error:
        fail(400, error)
    return mappings


@app.post("/api/forms")
def api_create_form(body: TemplateIn, conn=Depends(get_db)):
    if not body.upload_id or not UPLOAD_ID_PATTERN.match(body.upload_id):
        fail(400, "양식 파일을 먼저 올려 주세요.")
    file_name = f"{body.upload_id}.xlsx"
    if not template_path(file_name).exists():
        fail(400, "올린 양식 파일을 찾을 수 없습니다. 다시 올려 주세요.")
    mappings = validate_template_input(body, template_path(file_name))
    template_id = db.create_template(conn, body.name.strip(), body.lp_id, file_name, mappings)
    return {"id": template_id}


@app.put("/api/forms/{template_id}")
def api_update_form(template_id: int, body: TemplateIn, conn=Depends(get_db)):
    template = get_template_or_fail(conn, template_id)
    mappings = validate_template_input(body, existing_template_path(template))
    db.update_template(conn, template_id, body.name.strip(), body.lp_id, mappings)
    return {"id": template_id}


@app.delete("/api/forms/{template_id}")
def api_delete_form(template_id: int, conn=Depends(get_db)):
    template = get_template_or_fail(conn, template_id)
    db.delete_template(conn, template_id)
    template_path(template["file_path"]).unlink(missing_ok=True)
    return {"ok": True}


# ====================== 화면 C. 자료 생성 ======================

class GenerateIn(BaseModel):
    fund_id: int
    lp_id: int
    base_date: str
    template_id: int


def prepare_generation(conn, body: GenerateIn) -> dict:
    """양식을 채우는 데 필요한 값을 모은다."""
    snapshot = load_snapshot_or_fail(conn, body.fund_id, body.base_date)
    template = get_template_or_fail(conn, body.template_id)
    lp = db.get_lp(conn, body.lp_id)
    lp_metrics = calculator.calculate_lp_metrics(snapshot, lp["name"]) if lp else None
    if lp_metrics is None:
        fail(400, "선택한 기준일 데이터에 해당 LP가 없습니다.")
    values = template_filler.build_field_values(
        snapshot["fund_name"], lp["name"], snapshot["base_date"],
        calculator.calculate_fund_metrics(snapshot), lp_metrics)
    return {"snapshot": snapshot, "template": template, "lp": lp, "values": values,
            "path": existing_template_path(template)}


@app.post("/api/generate/preview")
def api_preview(body: GenerateIn, conn=Depends(get_db)):
    job = prepare_generation(conn, body)
    return template_filler.build_preview(job["path"], job["template"]["mappings"], job["values"])


@app.post("/api/generate/download")
def api_download(body: GenerateIn, conn=Depends(get_db)):
    job = prepare_generation(conn, body)
    content = template_filler.fill_workbook(job["path"], job["template"]["mappings"], job["values"])
    file_name = template_filler.make_file_name(
        job["snapshot"]["fund_name"], job["lp"]["name"], job["snapshot"]["base_date"],
        job["template"]["name"])
    db.add_history(conn, {
        "fund_id": body.fund_id, "lp_id": body.lp_id, "template_id": body.template_id,
        "fund_name": job["snapshot"]["fund_name"], "lp_name": job["lp"]["name"],
        "base_date": job["snapshot"]["base_date"].isoformat(),
        "template_name": job["template"]["name"], "file_name": file_name,
    })
    quoted = quote(file_name)
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quoted}",
                 "X-File-Name": quoted})


@app.get("/api/history")
def api_history(conn=Depends(get_db)):
    return db.list_history(conn)
