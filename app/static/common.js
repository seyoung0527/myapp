// 공통 화면 도우미: 알림, 확인 창, 서버 요청, 숫자 표시, 엑셀 모양 표

/**
 * 화면 오른쪽 위에 알림을 띄운다.
 * @param {"success"|"warning"|"error"} type
 */
function showToast(type, message) {
  const area = document.getElementById("toast-area");
  const toast = document.createElement("div");
  toast.className = "toast toast-" + type;
  toast.textContent = message;
  area.appendChild(toast);
  setTimeout(() => toast.remove(), type === "error" ? 7000 : 4000);
}

/** 확인 창. 확인을 누르면 true, 취소면 false. */
function confirmDialog(message, okLabel, okClass = "btn-primary") {
  return new Promise((resolve) => {
    const overlay = document.createElement("div");
    overlay.className = "modal-overlay";
    overlay.innerHTML = `
      <div class="modal" role="dialog" aria-modal="true">
        <div class="modal-message"></div>
        <div class="row modal-buttons">
          <span class="spacer"></span>
          <button class="btn ${okClass}" data-answer="yes"></button>
          <button class="btn" data-answer="no">취소</button>
        </div>
      </div>`;
    overlay.querySelector(".modal-message").textContent = message;
    overlay.querySelector('[data-answer="yes"]').textContent = okLabel;
    overlay.addEventListener("click", (e) => {
      const answer = e.target.dataset.answer;
      if (!answer) return;
      overlay.remove();
      resolve(answer === "yes");
    });
    document.body.appendChild(overlay);
    overlay.querySelector('[data-answer="no"]').focus();
  });
}

/** 서버 요청. 실패하면 서버가 보낸 오류 문구로 Error를 던진다. */
async function requestJson(url, options = {}) {
  const response = await fetch(url, options);
  if (!response.ok) throw new Error(await readErrorMessage(response));
  return response.json();
}

async function readErrorMessage(response) {
  try {
    const body = await response.json();
    if (typeof body.detail === "string") return body.detail;
  } catch (_) { /* 본문이 JSON이 아님 */ }
  return `요청을 처리하지 못했습니다. (오류 코드 ${response.status})`;
}

function sendJson(url, method, data) {
  return requestJson(url, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
}

/** 금액: 천 단위 콤마. 값이 없으면 '-' */
function formatWon(value) {
  return value === null || value === undefined ? "-" : Number(value).toLocaleString("ko-KR");
}

/** 비율·IRR: % 소수 둘째 자리. 값이 없으면 대체 문구 */
function formatPercent(value, emptyText = "-") {
  return value === null || value === undefined ? emptyText : (value * 100).toFixed(2) + "%";
}

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text;
  return div.innerHTML;
}

/** 1 → A, 27 → AA */
function columnLetter(index) {
  let letters = "";
  while (index > 0) {
    const rest = (index - 1) % 26;
    letters = String.fromCharCode(65 + rest) + letters;
    index = Math.floor((index - 1) / 26);
  }
  return letters;
}

/**
 * 엑셀 모양 표를 그린다 (행 번호, 열 문자 포함).
 * options.cellClass(addr), options.cellNote(addr), options.onCellClick(addr)
 */
function renderSheetGrid(container, sheet, options = {}) {
  const table = document.createElement("table");
  table.className = "sheet-table";
  const head = ["<tr><th></th>"];
  for (let c = 1; c <= sheet.max_col; c++) head.push(`<th>${columnLetter(c)}</th>`);
  head.push("</tr>");
  const body = [];
  for (let r = 1; r <= sheet.max_row; r++) {
    body.push(`<tr><th>${r}</th>`);
    for (let c = 1; c <= sheet.max_col; c++) {
      const addr = columnLetter(c) + r;
      const cls = options.cellClass ? options.cellClass(addr) : "";
      const note = options.cellNote ? options.cellNote(addr) : "";
      const text = escapeHtml(sheet.cells[addr] || "");
      const noteHtml = note ? `<span class="cell-note">${escapeHtml(note)}</span>` : "";
      body.push(`<td data-addr="${addr}" class="${cls}">${text}${noteHtml}</td>`);
    }
    body.push("</tr>");
  }
  table.innerHTML = `<thead>${head.join("")}</thead><tbody>${body.join("")}</tbody>`;
  if (options.onCellClick) {
    table.addEventListener("click", (e) => {
      const td = e.target.closest("td[data-addr]");
      if (td) options.onCellClick(td.dataset.addr);
    });
  }
  container.innerHTML = "";
  container.appendChild(table);
}

/** 시트 탭 버튼을 그린다. */
function renderSheetTabs(container, sheets, activeName, onSelect) {
  container.innerHTML = "";
  sheets.forEach((sheet) => {
    const button = document.createElement("button");
    button.textContent = sheet.name;
    button.className = sheet.name === activeName ? "active" : "";
    button.addEventListener("click", () => onSelect(sheet.name));
    container.appendChild(button);
  });
}
