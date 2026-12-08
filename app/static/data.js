// 화면 A. 데이터 관리

const STATUS_VIEW = {
  saved: ["저장됨", "status-ok"],
  warning: ["경고", "status-warn"],
  error: ["오류", "status-err"],
  skipped: ["취소", ""],
};

let selectedFiles = [];
let selectedFundId = null;

/** 오늘 기준 직전 분기말 날짜를 'YYYY-MM-DD'로 돌려준다. */
function previousQuarterEnd(today) {
  const quarterStartMonth = Math.floor(today.getMonth() / 3) * 3;
  const end = new Date(today.getFullYear(), quarterStartMonth, 0);
  const mm = String(end.getMonth() + 1).padStart(2, "0");
  const dd = String(end.getDate()).padStart(2, "0");
  return `${end.getFullYear()}-${mm}-${dd}`;
}

// ---------- 파일 선택 ----------

function setSelectedFiles(fileList) {
  const files = Array.from(fileList);
  const isExcel = (f) => f.name.toLowerCase().endsWith(".xlsx");
  if (files.some((f) => !isExcel(f))) showToast("error", "엑셀(.xlsx) 파일만 올릴 수 있습니다.");
  selectedFiles = files.filter(isExcel);
  document.getElementById("selected-files").textContent =
    selectedFiles.length > 0 ? `${selectedFiles.length}개 파일 선택됨` : "선택한 파일 없음";
  document.getElementById("upload-btn").disabled = selectedFiles.length === 0;
}

function setupDropzone() {
  const dropzone = document.getElementById("dropzone");
  const input = document.getElementById("file-input");
  dropzone.addEventListener("click", () => input.click());
  input.addEventListener("change", () => setSelectedFiles(input.files));
  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    setSelectedFiles(e.dataTransfer.files);
  });
}

// ---------- 업로드 ----------

function postFiles(files, baseDate, overwrite) {
  const form = new FormData();
  form.append("base_date", baseDate);
  form.append("overwrite", overwrite ? "true" : "false");
  files.forEach((f) => form.append("files", f));
  return requestJson("/api/funds/upload", { method: "POST", body: form });
}

async function resolveExisting(results, baseDate) {
  const existing = results.filter((r) => r.status === "exists");
  if (existing.length === 0) return results;
  const names = existing.map((r) => `· ${r.fund_name} (${r.file_name})`).join("\n");
  const ok = await confirmDialog(
    `이미 저장된 데이터가 있습니다. 덮어쓸까요?\n기준일 ${baseDate}\n${names}`, "덮어쓰기");
  if (!ok) {
    return results.map((r) => r.status === "exists"
      ? { ...r, status: "skipped", messages: ["덮어쓰지 않았습니다."] } : r);
  }
  const files = selectedFiles.filter((f) => existing.some((r) => r.file_name === f.name));
  const again = (await postFiles(files, baseDate, true)).results;
  return results.map((r) => again.find((a) => a.file_name === r.file_name) || r);
}

async function upload() {
  const baseDate = document.getElementById("base-date").value;
  if (!baseDate) {
    showToast("error", "기준일을 선택해 주세요.");
    return;
  }
  const button = document.getElementById("upload-btn");
  button.disabled = true;
  try {
    const first = (await postFiles(selectedFiles, baseDate, false)).results;
    const results = await resolveExisting(first, baseDate);
    renderValidation(results);
    notifyUploadResult(results);
    await refreshFundList();
  } catch (error) {
    showToast("error", error.message);
  } finally {
    button.disabled = selectedFiles.length === 0;
  }
}

function notifyUploadResult(results) {
  const count = (s) => results.filter((r) => r.status === s).length;
  const saved = count("saved") + count("warning");
  if (count("error") > 0) showToast("error", `${count("error")}개 파일에 오류가 있어 저장하지 않았습니다.`);
  if (count("warning") > 0) showToast("warning", `${count("warning")}개 파일은 경고와 함께 저장했습니다.`);
  if (saved > 0 && count("error") === 0 && count("warning") === 0) {
    showToast("success", `${saved}개 펀드 데이터를 저장했습니다.`);
  }
}

function renderValidation(results) {
  const rows = results.map((r) => {
    const [label, cls] = STATUS_VIEW[r.status] || [r.status, ""];
    const messages = r.messages.map(escapeHtml).join("<br>");
    return `<tr><td>${escapeHtml(r.file_name)}</td><td>${escapeHtml(r.fund_name || "-")}</td>
      <td class="${cls}">${label}</td><td>${messages || "-"}</td></tr>`;
  });
  document.getElementById("validation-body").innerHTML = rows.join("");
}

// ---------- 펀드 목록 ----------

async function refreshFundList() {
  const funds = await requestJson("/api/funds");
  renderFundList(funds);
  // 보고 있던 펀드가 있으면 미리보기도 새 데이터로 다시 불러온다.
  const current = funds.find((f) => String(f.id) === String(selectedFundId));
  if (current) await selectFund(current.id, current.name);
}

function renderFundList(funds) {
  const container = document.getElementById("fund-list");
  if (funds.length === 0) {
    container.innerHTML = '<div class="empty">아직 업로드된 펀드가 없습니다.<br>오른쪽에서 펀드 엑셀을 올려 주세요.</div>';
    return;
  }
  const rows = funds.map((f) => {
    const warn = f.status === "warning";
    const selected = String(f.id) === String(selectedFundId) ? "selected" : "";
    return `<tr class="clickable ${selected}" data-fund-id="${f.id}">
      <td>${escapeHtml(f.name)}</td><td>${f.latest_base_date}</td>
      <td class="${warn ? "status-warn" : "status-ok"}">${warn ? "경고" : "정상"}</td></tr>`;
  });
  container.innerHTML = `<table class="grid"><thead><tr><th>펀드명</th><th>최근 기준일</th><th>상태</th></tr></thead>
    <tbody>${rows.join("")}</tbody></table>`;
}

function setupFundListClick() {
  document.getElementById("fund-list").addEventListener("click", (e) => {
    const row = e.target.closest("tr[data-fund-id]");
    if (!row) return;
    document.querySelectorAll("#fund-list tr").forEach((tr) => tr.classList.toggle("selected", tr === row));
    selectFund(row.dataset.fundId, row.cells[0].textContent);
  });
}

// ---------- 미리보기 ----------

async function selectFund(fundId, fundName) {
  selectedFundId = fundId;
  document.getElementById("preview-title").textContent = `미리보기 — ${fundName}`;
  try {
    const options = await requestJson(`/api/funds/${fundId}/options`);
    const select = document.getElementById("preview-date");
    select.innerHTML = options.base_dates.map((d) => `<option value="${d}">${d}</option>`).join("");
    select.disabled = options.base_dates.length === 0;
    if (options.base_dates.length > 0) await loadSummary();
  } catch (error) {
    showToast("error", error.message);
  }
}

async function loadSummary() {
  const baseDate = document.getElementById("preview-date").value;
  try {
    const summary = await requestJson(
      `/api/funds/${selectedFundId}/summary?base_date=${encodeURIComponent(baseDate)}`);
    renderSummary(summary);
  } catch (error) {
    showToast("error", error.message);
  }
}

function renderSummary(summary) {
  const fund = summary.fund;
  document.getElementById("card-commitment").textContent = formatWon(fund.total_commitment);
  document.getElementById("card-contributed").textContent = formatWon(fund.contributed);
  document.getElementById("card-distributed").textContent = formatWon(fund.distributed);
  document.getElementById("card-nav").textContent = formatWon(fund.nav);
  document.getElementById("card-irr").textContent = formatPercent(fund.irr, "계산 불가");
  document.getElementById("preview-warnings").innerHTML =
    summary.warnings.map((w) => "⚠ " + escapeHtml(w)).join("<br>");
  document.getElementById("lp-body").innerHTML = summary.lps.map((lp) => `<tr>
      <td>${escapeHtml(lp.lp_name)}</td><td class="num">${formatWon(lp.commitment)}</td>
      <td class="num">${formatPercent(lp.share)}</td><td class="num">${formatWon(lp.contributed)}</td>
      <td class="num">${formatWon(lp.distributed)}</td><td class="num">${formatWon(lp.nav)}</td>
      <td class="num">${formatPercent(lp.irr, "계산 불가")}</td></tr>`).join("");
}

// ---------- 시작 ----------

document.getElementById("base-date").value = previousQuarterEnd(new Date());
setupDropzone();
setupFundListClick();
document.getElementById("upload-btn").addEventListener("click", upload);
document.getElementById("preview-date").addEventListener("change", loadSummary);
