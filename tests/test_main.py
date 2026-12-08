from datetime import date
from io import BytesIO
from urllib.parse import unquote

import pytest
from openpyxl import load_workbook

from tests.conftest import make_fund_workbook, make_template_workbook

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def upload_fund(client, base_date="2024-12-31", overwrite=False, content=None):
    files = [("files", ("펀드A.xlsx", content or make_fund_workbook(), XLSX))]
    data = {"base_date": base_date, "overwrite": str(overwrite).lower()}
    return client.post("/api/funds/upload", data=data, files=files).json()["results"]


def register_template(client, mappings):
    upload = client.post("/api/forms/upload", files={"file": ("양식.xlsx", make_template_workbook(), XLSX)})
    body = {"name": "분기 양식", "lp_id": None, "upload_id": upload.json()["upload_id"], "mappings": mappings}
    return client.post("/api/forms", json=body)


# ---------- 화면 ----------

def test_root_redirects_to_data_page(client):
    response = client.get("/", follow_redirects=False)
    assert response.status_code in (302, 307)
    assert response.headers["location"] == "/data"


@pytest.mark.parametrize("url, expected_texts", [
    ("/data", ["펀드 엑셀 업로드", "아직 업로드된 펀드가 없습니다.", "검증 결과"]),
    ("/forms", ["새 양식 등록", "등록된 양식이 없습니다.", "LP 지분율"]),
    ("/generate", ["자료 만들기", "보낸 이력", "아직 생성한 자료가 없습니다.",
                   "펀드, LP, 기준일, 양식을 모두 선택해 주세요."]),
])
def test_pages_show_layout_and_empty_states(client, url, expected_texts):
    response = client.get(url)
    assert response.status_code == 200
    assert "LP 요청자료 자동 작성기" in response.text
    for text in expected_texts:
        assert text in response.text


# ---------- 펀드 업로드 ----------

def test_upload_saves_and_asks_before_overwrite(client):
    assert upload_fund(client)[0]["status"] == "saved"
    assert upload_fund(client)[0]["status"] == "exists"
    assert upload_fund(client, overwrite=True)[0]["status"] == "saved"
    funds = client.get("/api/funds").json()
    assert [(f["name"], f["latest_base_date"]) for f in funds] == [("테스트1호펀드", "2024-12-31")]


def test_upload_with_error_is_not_saved(client):
    bad = make_fund_workbook(commitments=[("소나무연금기금", 1), ("은빛공제회", 1)])
    result = upload_fund(client, content=bad)[0]
    assert result["status"] == "error"
    assert client.get("/api/funds").json() == []


def test_summary_calculates_metrics(client):
    upload_fund(client)
    fund_id = client.get("/api/funds").json()[0]["id"]
    summary = client.get(f"/api/funds/{fund_id}/summary", params={"base_date": "2024-12-31"}).json()
    assert summary["fund"]["contributed"] == 500_000_000
    assert summary["fund"]["distributed"] == 100_000_000
    lp = next(x for x in summary["lps"] if x["lp_name"] == "소나무연금기금")
    assert lp["nav"] == 660_000_000
    assert lp["irr"] > 0


# ---------- 양식 ----------

def test_template_requires_at_least_one_mapping(client):
    response = register_template(client, [])
    assert response.status_code == 400
    assert response.json()["detail"] == "연결된 칸이 없습니다. 최소 1개 이상 연결해 주세요."


def test_template_update_and_delete(client):
    template_id = register_template(
        client, [{"sheet_name": "요청자료", "cell_address": "B3", "field_key": "fund_name"}]).json()["id"]
    body = {"name": "새 이름", "lp_id": None, "mappings": [
        {"sheet_name": "요청자료", "cell_address": "B4", "field_key": "base_date"}]}
    assert client.put(f"/api/forms/{template_id}", json=body).status_code == 200
    form = client.get(f"/api/forms/{template_id}").json()
    assert form["name"] == "새 이름"
    assert form["mappings"][0]["cell_address"] == "B4"
    assert client.delete(f"/api/forms/{template_id}").status_code == 200
    assert client.get(f"/api/forms/{template_id}").status_code == 404


def test_missing_template_file_gives_clear_message(client, data_dir):
    template_id = register_template(
        client, [{"sheet_name": "요청자료", "cell_address": "B3", "field_key": "fund_name"}]).json()["id"]
    for path in (data_dir / "templates").glob("*.xlsx"):
        path.unlink()
    response = client.get(f"/api/forms/{template_id}")
    assert response.status_code == 404
    assert "양식 파일" in response.json()["detail"]


def test_lp_not_in_snapshot_is_error(client):
    upload_fund(client)
    upload_fund(client, base_date="2025-03-31", content=make_fund_workbook(
        commitments=[("소나무연금기금", 600_000_000), ("참새투자조합", 400_000_000)],
        flows=[(date(2023, 1, 2), "참새투자조합", "출자", 1000)]))
    fund_id = client.get("/api/funds").json()[0]["id"]
    lps = {lp["name"]: lp["id"] for lp in client.get(f"/api/funds/{fund_id}/options").json()["lps"]}
    template_id = register_template(
        client, [{"sheet_name": "요청자료", "cell_address": "B3", "field_key": "fund_name"}]).json()["id"]
    choice = {"fund_id": fund_id, "lp_id": lps["참새투자조합"], "base_date": "2024-12-31", "template_id": template_id}
    response = client.post("/api/generate/preview", json=choice)
    assert response.status_code == 400
    assert response.json()["detail"] == "선택한 기준일 데이터에 해당 LP가 없습니다."


# ---------- 자료 생성 (처음부터 끝까지) ----------

def test_preview_download_and_history(client):
    upload_fund(client)
    fund_id = client.get("/api/funds").json()[0]["id"]
    lps = client.get(f"/api/funds/{fund_id}/options").json()["lps"]
    lp_id = next(lp["id"] for lp in lps if lp["name"] == "소나무연금기금")
    template_id = register_template(client, [
        {"sheet_name": "요청자료", "cell_address": "B3", "field_key": "fund_name"},
        {"sheet_name": "요청자료", "cell_address": "B5", "field_key": "lp_commitment"},
        {"sheet_name": "요청자료", "cell_address": "B6", "field_key": "lp_contributed"},
    ]).json()["id"]
    choice = {"fund_id": fund_id, "lp_id": lp_id, "base_date": "2024-12-31", "template_id": template_id}

    preview = client.post("/api/generate/preview", json=choice).json()
    assert preview["summary"]["text"] == "연결된 칸 3개 중 3개 채움"
    assert preview["sheets"][0]["cells"]["B5"] == "600,000,000"

    response = client.post("/api/generate/download", json=choice)
    assert response.status_code == 200
    assert unquote(response.headers["X-File-Name"]) == "테스트1호펀드_소나무연금기금_2024-12-31_분기 양식.xlsx"
    ws = load_workbook(BytesIO(response.content))["요청자료"]
    assert ws["B5"].value == 600_000_000
    assert ws["B6"].value == 300_000_000

    history = client.get("/api/history").json()
    assert len(history) == 1
    assert history[0]["file_name"] == "테스트1호펀드_소나무연금기금_2024-12-31_분기 양식.xlsx"
