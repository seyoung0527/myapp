// 화면 C. 자료 생성 — 자료 만들기, 보낸 이력

const $ = (id) => document.getElementById(id);
const pageData = JSON.parse($("page-data").textContent);
let history = pageData.history;
let preview = null; // 마지막 미리보기 결과

// ---------- 탭 ----------

function setupTabs() {
  const buttons = document.querySelectorAll(".tabs[role=tablist] button[data-tab]");
  buttons.forEach((button) => {
    button.addEventListener("click", () => {
      buttons.forEach((b) => b.classList.toggle("active", b === button));
      document.querySelectorAll(".tab-panel").forEach((panel) => {
        panel.hidden = panel.id !== "tab-" + button.dataset.tab;
      });
    });
  });
}

// ---------- 선택 ----------

function fillOptions(select, items, placeholder = "선택") {
  select.innerHTML = `<option value="">${placeholder}</option>` +
    items.map((i) => `<option value="${escapeHtml(String(i.value))}">${escapeHtml(i.label)}</option>`).join("");
}

async function onFundChange() {
  const fundId = $("sel-fund").value;
  fillOptions($("sel-lp"), []);
  fillOptions($("sel-date"), []);
  if (fundId) {
    try {
      const options = await requestJson(`/api/funds/${fundId}/options`);
      fillOptions($("sel-lp"), options.lps.map((lp) => ({ value: lp.id, label: lp.name })));
      fillOptions($("sel-date"), options.base_dates.map((d) => ({ value: d, label: d })));
      if (options.base_dates.length) $("sel-date").value = options.base_dates[0];
    } catch (error) {
      showToast("error", error.message);
    }
  }
  fillFormOptions();
  onChoiceChange();
}

/** 사용 LP가 일치하는 양식을 위쪽에 보여 준다. */
function fillFormOptions() {
  const lpId = Number($("sel-lp").value) || null;
  const previous = $("sel-form").value;
  const matched = pageData.forms.filter((f) => lpId && f.lp_id === lpId);
  const others = pageData.forms.filter((f) => !(lpId && f.lp_id === lpId));
  const items = [
    ...matched.map((f) => ({ value: f.id, label: `${f.name} (이 LP 양식)` })),
    ...others.map((f) => ({ value: f.id, label: f.name })),
  ];
  fillOptions($("sel-form"), items);
  if (items.some((i) => String(i.value) === previous)) $("sel-form").value = previous;
  else if (matched.length === 1) $("sel-form").value = matched[0].id;
}

function currentChoice() {
  return {
    fund_id: Number($("sel-fund").value),
    lp_id: Number($("sel-lp").value),
    base_date: $("sel-date").value,
    template_id: Number($("sel-form").value),
  };
}

function onChoiceChange() {
  const allChosen = Array.from(document.querySelectorAll(".choice")).every((s) => s.value !== "");
  $("preview-btn").disabled = !allChosen;
  $("choice-hint").hidden = allChosen;
  // 선택이 바뀌면 이전 미리보기로 내려받지 않게 막는다.
  $("download-btn").disabled = true;
  if (preview) {
    preview = null;
    $("preview-summary").textContent = "선택이 바뀌었습니다. [미리보기]를 다시 눌러 주세요.";
  }
}

// ---------- 미리보기 ----------

async function showPreview() {
  try {
    const result = await sendJson("/api/generate/preview", "POST", currentChoice());
    preview = { choice: currentChoice(), ...result };
    $("preview-summary").textContent = result.summary.text;
    showPreviewSheet(result.sheets[0].name);
    $("download-btn").disabled = false;
  } catch (error) {
    showToast("error", error.message);
  }
}

function showPreviewSheet(name) {
  renderSheetTabs($("preview-tabs"), preview.sheets, name, showPreviewSheet);
  const sheet = preview.sheets.find((s) => s.name === name);
  renderSheetGrid($("preview-view"), sheet, {
    cellClass: (addr) => {
      const status = sheet.status[addr];
      return status === "filled" ? "cell-filled" : status === "empty" ? "cell-empty" : "";
    },
  });
}

// ---------- 다운로드 ----------

async function download(choice) {
  const response = await fetch("/api/generate/download", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(choice),
  });
  if (!response.ok) throw new Error(await readErrorMessage(response));
  const fileName = decodeURIComponent(response.headers.get("X-File-Name") || "download.xlsx");
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = fileName;
  link.click();
  URL.revokeObjectURL(url);
  return fileName;
}

async function downloadAndRecord(choice) {
  try {
    const fileName = await download(choice);
    showToast("success", `${fileName} 파일을 내려받았습니다.`);
    history = await requestJson("/api/history");
    renderHistory();
  } catch (error) {
    showToast("error", error.message);
  }
}

// ---------- 보낸 이력 ----------

function fillHistoryFilters() {
  const unique = (key) => [...new Set(history.map((h) => h[key]))].sort();
  for (const [id, key] of [["flt-fund", "fund_name"], ["flt-lp", "lp_name"]]) {
    const previous = $(id).value;
    fillOptions($(id), unique(key).map((v) => ({ value: v, label: v })), "전체");
    $(id).value = previous;
  }
}

function filteredHistory() {
  const fund = $("flt-fund").value;
  const lp = $("flt-lp").value;
  const from = $("flt-from").value;
  const to = $("flt-to").value;
  return history.filter((h) => {
    const day = h.created_at.slice(0, 10);
    return (!fund || h.fund_name === fund) && (!lp || h.lp_name === lp)
      && (!from || day >= from) && (!to || day <= to);
  });
}

function renderHistory() {
  fillHistoryFilters();
  const items = filteredHistory();
  const body = $("history-body");
  if (history.length === 0) {
    body.innerHTML = '<tr><td colspan="7" class="empty">아직 생성한 자료가 없습니다.</td></tr>';
    return;
  }
  if (items.length === 0) {
    body.innerHTML = '<tr><td colspan="7" class="empty">조건에 맞는 이력이 없습니다.</td></tr>';
    return;
  }
  body.innerHTML = items.map((h) => `<tr>
      <td>${h.created_at}</td><td>${escapeHtml(h.fund_name)}</td><td>${escapeHtml(h.lp_name)}</td>
      <td>${h.base_date}</td><td>${escapeHtml(h.template_name)}</td><td>${escapeHtml(h.file_name)}</td>
      <td><button class="btn" data-history-id="${h.id}">다시 받기</button></td></tr>`).join("");
}

function redownload(e) {
  const button = e.target.closest("button[data-history-id]");
  if (!button) return;
  const h = history.find((item) => String(item.id) === button.dataset.historyId);
  downloadAndRecord({ fund_id: h.fund_id, lp_id: h.lp_id, base_date: h.base_date, template_id: h.template_id });
}

// ---------- 시작 ----------

setupTabs();
fillFormOptions();
$("sel-fund").addEventListener("change", onFundChange);
$("sel-lp").addEventListener("change", () => { fillFormOptions(); onChoiceChange(); });
$("sel-date").addEventListener("change", onChoiceChange);
$("sel-form").addEventListener("change", onChoiceChange);
$("preview-btn").addEventListener("click", showPreview);
$("download-btn").addEventListener("click", () => downloadAndRecord(preview.choice));
document.querySelectorAll(".history-filter").forEach((f) => f.addEventListener("change", renderHistory));
$("history-body").addEventListener("click", redownload);
onChoiceChange();
renderHistory();
