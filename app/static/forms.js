// 화면 B. 양식 관리

const $ = (id) => document.getElementById(id);

// 편집 중인 양식 상태
const state = {
  formId: null,        // 저장된 양식이면 id
  uploadId: null,      // 새로 올린 양식 파일 id
  sheets: [],
  activeSheet: null,
  selectedCell: null,
  mappings: new Map(), // "시트!A1" → 항목 키
};

const FIELD_LABELS = Object.fromEntries(
  Array.from($("field-select").querySelectorAll("option[value]"))
    .filter((o) => o.value).map((o) => [o.value, o.textContent]));

const mappingKey = (sheet, addr) => `${sheet}!${addr}`;

/** "시트!A1" → ["시트", "A1"] (시트 이름에 !가 있어도 마지막 !로 나눈다) */
function splitKey(key) {
  const i = key.lastIndexOf("!");
  return [key.slice(0, i), key.slice(i + 1)];
}

// ---------- 편집 영역 그리기 ----------

function renderEditor() {
  const loaded = state.sheets.length > 0;
  $("form-name").disabled = !loaded;
  $("form-lp").disabled = !loaded;
  $("save-form-btn").disabled = !loaded;
  $("delete-form-btn").disabled = state.formId === null;
  renderSheetTabs($("sheet-tabs"), state.sheets, state.activeSheet, selectSheet);
  renderSheet();
  renderCellPanel();
  renderMappingList();
}

function renderSheet() {
  const sheet = state.sheets.find((s) => s.name === state.activeSheet);
  if (!sheet) return;
  renderSheetGrid($("sheet-view"), sheet, {
    cellClass: (addr) => {
      const classes = [];
      if (state.mappings.has(mappingKey(sheet.name, addr))) classes.push("mapped");
      if (state.selectedCell === addr) classes.push("selected");
      return classes.join(" ");
    },
    cellNote: (addr) => FIELD_LABELS[state.mappings.get(mappingKey(sheet.name, addr))] || "",
    onCellClick: selectCell,
  });
}

function renderCellPanel() {
  const cell = state.selectedCell;
  $("selected-cell").textContent = cell ? `${state.activeSheet} ${cell}` : "-";
  const current = cell ? state.mappings.get(mappingKey(state.activeSheet, cell)) : null;
  $("field-select").value = current || "";
  $("link-btn").disabled = !cell;
  $("unlink-btn").disabled = !current;
}

function renderMappingList() {
  const list = $("mapping-list");
  if (state.mappings.size === 0) {
    list.textContent = "연결된 칸이 없습니다.";
    return;
  }
  list.innerHTML = Array.from(state.mappings.entries()).map(([key, field]) => {
    const [sheet, addr] = splitKey(key);
    return `<div class="mapping-item" data-sheet="${escapeHtml(sheet)}" data-addr="${addr}">
      <span>${escapeHtml(sheet)} ${addr}</span><span>→ ${escapeHtml(FIELD_LABELS[field] || field)}</span></div>`;
  }).join("");
}

// ---------- 조작 ----------

function selectSheet(name) {
  state.activeSheet = name;
  state.selectedCell = null;
  renderEditor();
}

function selectCell(addr) {
  state.selectedCell = addr;
  renderSheet();
  renderCellPanel();
}

function linkCell() {
  const field = $("field-select").value;
  if (!field) {
    showToast("warning", "연결할 데이터 항목을 선택해 주세요.");
    return;
  }
  state.mappings.set(mappingKey(state.activeSheet, state.selectedCell), field);
  renderSheet();
  renderCellPanel();
  renderMappingList();
}

function unlinkCell() {
  state.mappings.delete(mappingKey(state.activeSheet, state.selectedCell));
  renderSheet();
  renderCellPanel();
  renderMappingList();
}

function jumpToMapping(e) {
  const item = e.target.closest(".mapping-item");
  if (!item) return;
  state.activeSheet = item.dataset.sheet;
  state.selectedCell = item.dataset.addr;
  renderEditor();
}

function loadIntoEditor({ formId, uploadId, name, lpId, sheets, mappings }) {
  Object.assign(state, {
    formId, uploadId, sheets,
    activeSheet: sheets.length ? sheets[0].name : null,
    selectedCell: null,
    mappings: new Map(mappings.map((m) => [mappingKey(m.sheet_name, m.cell_address), m.field_key])),
  });
  $("form-name").value = name;
  $("form-lp").value = lpId ?? "";
  renderEditor();
}

function resetEditor() {
  loadIntoEditor({ formId: null, uploadId: null, name: "", lpId: null, sheets: [], mappings: [] });
  $("sheet-tabs").innerHTML = "";
  $("sheet-view").innerHTML =
    '<div class="empty">[새 양식 등록]으로 엑셀 양식을 올리거나, 왼쪽 목록에서 양식을 선택하세요.</div>';
}

// ---------- 서버 ----------

async function uploadNewForm() {
  const file = $("form-file-input").files[0];
  $("form-file-input").value = "";
  if (!file) return;
  if (!file.name.toLowerCase().endsWith(".xlsx")) {
    showToast("error", "엑셀(.xlsx) 파일만 올릴 수 있습니다.");
    return;
  }
  const form = new FormData();
  form.append("file", file);
  try {
    const result = await requestJson("/api/forms/upload", { method: "POST", body: form });
    const name = file.name.replace(/\.xlsx$/i, "");
    loadIntoEditor({ formId: null, uploadId: result.upload_id, name, lpId: null, sheets: result.sheets, mappings: [] });
    document.querySelectorAll("#form-list tr").forEach((tr) => tr.classList.remove("selected"));
    showToast("success", "양식을 불러왔습니다. 칸을 클릭해 데이터 항목을 연결하세요.");
  } catch (error) {
    showToast("error", error.message);
  }
}

async function openForm(formId) {
  try {
    const form = await requestJson(`/api/forms/${formId}`);
    loadIntoEditor({ formId: form.id, uploadId: null, name: form.name, lpId: form.lp_id,
                     sheets: form.sheets, mappings: form.mappings });
  } catch (error) {
    showToast("error", error.message);
  }
}

function collectForm() {
  const mappings = Array.from(state.mappings.entries()).map(([key, field]) => {
    const [sheet_name, cell_address] = splitKey(key);
    return { sheet_name, cell_address, field_key: field };
  });
  const lp = $("form-lp").value;
  return { name: $("form-name").value.trim(), lp_id: lp ? Number(lp) : null,
           upload_id: state.uploadId, mappings };
}

async function saveForm() {
  const data = collectForm();
  if (!data.name) return showToast("error", "양식 이름을 입력해 주세요.");
  if (data.mappings.length === 0) return showToast("error", "연결된 칸이 없습니다. 최소 1개 이상 연결해 주세요.");
  try {
    const saved = state.formId === null
      ? await sendJson("/api/forms", "POST", data)
      : await sendJson(`/api/forms/${state.formId}`, "PUT", data);
    state.formId = saved.id;
    state.uploadId = null;
    renderEditor();
    await refreshFormList();
    showToast("success", "양식을 저장했습니다.");
  } catch (error) {
    showToast("error", error.message);
  }
}

async function deleteForm() {
  const name = $("form-name").value || "이 양식";
  const ok = await confirmDialog(`'${name}' 양식을 삭제할까요?\n삭제하면 되돌릴 수 없습니다.`, "삭제", "btn-danger");
  if (!ok) return;
  try {
    await requestJson(`/api/forms/${state.formId}`, { method: "DELETE" });
    resetEditor();
    await refreshFormList();
    showToast("success", "양식을 삭제했습니다.");
  } catch (error) {
    showToast("error", error.message);
  }
}

async function refreshFormList() {
  const forms = await requestJson("/api/forms");
  const container = $("form-list");
  if (forms.length === 0) {
    container.innerHTML = '<div class="empty">등록된 양식이 없습니다.<br>[새 양식 등록]을 눌러 LP 양식을 올려 주세요.</div>';
    return;
  }
  const rows = forms.map((f) => `<tr class="clickable ${f.id === state.formId ? "selected" : ""}" data-form-id="${f.id}">
      <td>${escapeHtml(f.name)}</td><td>${escapeHtml(f.lp_name || "-")}</td>
      <td class="num">${f.mapping_count}</td><td>${f.created_at}</td></tr>`);
  container.innerHTML = `<table class="grid"><thead><tr><th>양식 이름</th><th>사용 LP</th><th>연결된 칸</th><th>등록일</th></tr></thead>
    <tbody>${rows.join("")}</tbody></table>`;
}

// ---------- 시작 ----------

$("new-form-btn").addEventListener("click", () => $("form-file-input").click());
$("form-file-input").addEventListener("change", uploadNewForm);
$("form-list").addEventListener("click", (e) => {
  const row = e.target.closest("tr[data-form-id]");
  if (!row) return;
  document.querySelectorAll("#form-list tr").forEach((tr) => tr.classList.toggle("selected", tr === row));
  openForm(row.dataset.formId);
});
$("link-btn").addEventListener("click", linkCell);
$("unlink-btn").addEventListener("click", unlinkCell);
$("mapping-list").addEventListener("click", jumpToMapping);
$("save-form-btn").addEventListener("click", saveForm);
$("delete-form-btn").addEventListener("click", deleteForm);
