import { BOARD_FONTS, TEXT_DEFAULTS, boardTextStyle, boardTextCSS } from "./canvas-board-typography.js?v=4";
import { mountBoardExport } from "./canvas-board-export.js?v=21";
import { hasBoardMarkdown, renderBoardMarkdown } from "./canvas-board-markdown.js?v=2";
import { bulbSourceUrl, bulbImageUrl, bulbStyle, applyBoardBulbStyles, clearBulbImageCache } from "./canvas-board-bulbs.js?v=3";
import { mountBoardShortcuts } from "./canvas-board-shortcuts.js?v=1";
import { mountRowLabelGestures, rowLabelMarkup } from "./canvas-board-label.js?v=2";
import { canvasTableFits, copyCanvasTable, readCanvasTable, clearCanvasTable } from "./canvas-board-transfer.js?v=2";
import { shiftSelection, toggleSelection } from "./canvas-board-groups.js?v=2";
import { buildBenchmarkFolders } from "./benchmark-folders.js?v=13";
import { buildFolderTree, folderDirectory, mountFolderBrowser } from "./folder-organizer.js?v=6";
import { chineseText, promptMarkup, resultPrompts, translatePrompts } from "./display-prompt.js?v=1";

const $ = selector => document.querySelector(selector);
const escapeHtml = value => String(value ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#039;");
const uid = () => [...crypto.getRandomValues(new Uint8Array(16))].map(value => value.toString(16).padStart(2, "0")).join("");
const emptyCell = () => ({ id: uid(), kind: "empty", url: "", caption: "", text: "", caption_style: null, text_style: null, provenance: {} });
const newRow = count => ({ id: uid(), label: "", row_label_style: null, cells: Array.from({ length: count }, emptyCell) });
const state = { board: null, boards: [], selected: null, textTarget: null, dirty: false, conflict: false, sequence: 0,
  activeRow: null, group: null, choosing: null, clipboard: null, bulbIds: new Set(), imageRatios: new Map(),
  openRowLabel: null, openCaption: null, undo: [],
  catalog: { methods: [], benchmarks: [] }, assets: [], assetPage: 1, assetPages: 1, assetRequest: 0 };
let saveTimer, searchTimer, saving = null, dragData = null, renderVersion = 0, editedField = null;
let deletingBoard = false;
const draftKey = id => `canvas-board-draft:${id}`;
const layout = () => ({ title: state.board.title, cell_width: state.board.cell_width, rows: structuredClone(state.board.rows),
  text_styles: structuredClone(state.board.text_styles || TEXT_DEFAULTS), column_labels: state.board.column_labels.slice() });
const displayImageUrl = bulbSourceUrl;

function imageDetails(cell, recovered = {}) {
  const provenance = cell.provenance || {};
  let record = { ...provenance, ...recovered };
  if (!record.prompt && provenance.request) {
    try { record = { ...JSON.parse(provenance.request), ...record }; }
    catch { /* Older image records may not contain a JSON request. */ }
  }
  const heading = [cell.caption, provenance.pipeline ? `模型：${provenance.pipeline}` : ""].filter(Boolean).map(text => `<p>${escapeHtml(text)}</p>`).join("");
  const prompts = provenance.role === "input" && !record.generation_prompt
    ? promptMarkup(record.prompt_original || record.prompt, record.prompt_zh, { label: "提示词" }) : resultPrompts(record);
  return heading + prompts;
}

async function api(path, body, method = "POST") {
  const options = body === undefined ? {} : {
    method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  };
  if (path.startsWith("/api/canvas/boards")) options.signal = AbortSignal.timeout(8000);
  const response = await fetch(path, options).catch(error => {
    if (error.name === "TimeoutError") throw new Error("画布请求超时，请重试");
    throw error;
  });
  const data = await response.json();
  if (!response.ok) {
    const error = new Error(typeof data.detail === "string" ? data.detail : (data.detail || []).map(item => item.msg).join("；") || "请求失败");
    error.status = response.status; throw error;
  }
  return data;
}

function showError(error) { $("#boardError").textContent = error.message || String(error); $("#boardError").classList.remove("hidden"); }
function clearError() { $("#boardError").classList.add("hidden"); }
function showSaveStatus(saved, message) {
  const status = $("#saveStatus");
  status.dataset.saveState = saved ? "saved" : "pending";
  status.title = message;
  status.firstElementChild.textContent = message;
}
function stash() {
  try { localStorage.setItem(draftKey(state.board.id), JSON.stringify(state.board)); return true; }
  catch { showSaveStatus(false, "浏览器草稿存储不可用，请保存到服务器"); return false; }
}
function checkpoint() { state.undo.push(layout()); if (state.undo.length > 40) state.undo.shift(); $("#undoBoardBtn").disabled = false; }
function changed() {
  state.sequence++; state.dirty = true;
  if (stash()) showSaveStatus(false, "等待自动保存…");
  clearTimeout(saveTimer);
  saveTimer = setTimeout(saveBoard, 800);
}
function edit(action, render = true) {
  if (!state.board || deletingBoard) return false;
  checkpoint();
  action();
  state.board.column_labels = state.board.column_labels.slice(0, columnCount());
  changed();
  if (render) renderBoard();
  return true;
}

async function saveBoard() {
  if (deletingBoard) return !state.dirty;
  clearTimeout(saveTimer);
  if (saving) { await saving; return state.dirty ? saveBoard() : true; }
  if (!state.dirty) return true;
  const sequence = state.sequence, boardId = state.board.id, title = state.board.title;
  const recovering = state.conflict;
  const payload = { ...layout(), revision: state.board.revision };
  if (recovering) payload.title = `${title.slice(0, 110)} · 自动恢复`;
  showSaveStatus(false, "自动保存中…");
  let ok = false;
  saving = (async () => {
    try {
      // Save a conflicting draft as its own board rather than overwrite newer edits.
      const saved = recovering ? await api("/api/canvas/boards", payload)
        : await api(`/api/canvas/boards/${boardId}`, payload, "PUT");
      if (recovering) {
        state.board.id = saved.id;
        if (state.board.title === title) state.board.title = saved.title;
        $("#boardTitle").value = state.board.title;
        history.replaceState(null, "", `#${saved.id}`);
        localStorage.setItem("canvas-board-current", saved.id);
        state.boards.unshift(saved);
        localStorage.removeItem(draftKey(boardId));
      }
      state.conflict = false;
      state.board.revision = saved.revision; state.board.updated_at = saved.updated_at;
      state.dirty = state.sequence !== sequence;
      if (state.dirty) stash(); else localStorage.removeItem(draftKey(saved.id));
      if (!recovering) state.boards = state.boards.map(board => board.id === boardId ? saved : board);
      renderBoardList(); clearError();
      showSaveStatus(!state.dirty, state.dirty ? "等待自动保存…" : recovering ? "已自动保存为恢复副本" : "已自动保存到服务器");
      ok = true;
    } catch (error) {
      state.conflict = recovering || error.status === 409;
      stash();
      showSaveStatus(false, "自动保存失败 · 草稿已保留，正在重试…");
      showError(error);
    }
  })();
  await saving; saving = null;
  if (deletingBoard) return ok;
  if (ok && state.dirty) return saveBoard();
  if (!ok && state.conflict && !recovering) return saveBoard();
  if (!ok && state.dirty) saveTimer = setTimeout(saveBoard, 2000);
  return ok;
}

function renderBoardList() {
  $("#boardSelect").innerHTML = state.boards.map(board => `<option value="${board.id}">${escapeHtml(board.title)}</option>`).join("");
  $("#boardSelect").value = state.board?.id || state.boards[0]?.id || "";
  renderBoardFolders(state.boards.map(board => ({ name: board.id, label: board.title })), $("#boardSelect").value);
}
function syncBoardControls() {
  $(".board-toolbar").inert = deletingBoard;
  $(".board-layout").inert = deletingBoard || !state.board;
  for (const id of ["boardTitle", "saveBoardBtn", "copyBoardBtn", "exportBoardBtn", "deleteBoardBtn"]) {
    $("#" + id).disabled = !state.board;
  }
}
async function openBoard(id, receivedBoard = null) {
  clearTimeout(saveTimer);
  clearBulbImageCache();
  const board = receivedBoard ? structuredClone(receivedBoard) : await api(`/api/canvas/boards/${id}`);
  let draft;
  try { draft = JSON.parse(localStorage.getItem(draftKey(id)) || "null"); } catch { /* A damaged local draft must not hide the saved board. */ }
  state.board = draft?.id === id ? draft : board;
  state.board.column_labels ??= [];
  state.conflict = Boolean(draft && draft.revision !== board.revision);
  state.dirty = Boolean(draft); state.undo = []; state.selected = null; state.activeRow = null; state.group = null;
  state.choosing = null; state.textTarget = null; state.bulbIds.clear(); state.sequence++;
  state.openRowLabel = state.openCaption = null;
  history.replaceState(null, "", `#${id}`);
  localStorage.setItem("canvas-board-current", id);
  $("#boardTitle").value = state.board.title;
  $("#cellSize").value = state.board.cell_width;
  showSaveStatus(!draft, draft ? "已恢复本地草稿 · 正在自动保存…" : "自动保存已开启 · 已保存到服务器");
  clearError(); renderBoardList(); renderBoard(); syncBoardControls();
  if (draft && !deletingBoard) await saveBoard();
}
async function createBoard(copy = false) {
  if (!copy && !(await saveBoard())) return;
  if (saving) await saving;
  const oldId = state.board?.id, sequence = state.sequence;
  const payload = copy ? { ...layout(), title: `${state.board.title.slice(0, 110)} · 副本` }
    : { title: "未命名 Canvas", cell_width: 240, rows: [newRow(3), newRow(2)] };
  clearTimeout(saveTimer);
  const board = await api("/api/canvas/boards", payload);
  if (copy && state.sequence === sequence) localStorage.removeItem(draftKey(oldId));
  state.boards.unshift(board); await openBoard(board.id, board);
}

function findCell(id) {
  for (const row of state.board?.rows || []) {
    const index = row.cells.findIndex(cell => cell.id === id);
    if (index >= 0) return { row, index, cell: row.cells[index] };
  }
  return null;
}
function selectCell(id) {
  state.group = null;
  state.selected = id;
  const row = findCell(id)?.row;
  if (row) state.activeRow = row.id;
  if (state.choosing && state.choosing !== id) closeCellChoices();
  syncSelection();
}
function activeRow() {
  return state.board?.rows.find(row => row.id === state.activeRow);
}
function columnCount() {
  return state.board?.rows.reduce((count, row) => Math.max(count, row.cells.length), 0) || 0;
}
function columnLabels(count = columnCount()) {
  return Array.from({ length: count }, (_, index) => state.board.column_labels[index] || "");
}
function setGroup(selection) {
  state.group = selection;
  state.selected = null;
  state.activeRow = selection?.axis === "row" ? [...selection.values][0] : null;
  closeCellChoices();
  syncSelection();
}
function groupIndices(axis) {
  if (state.group?.axis !== axis) return [];
  return axis === "row"
    ? state.board.rows.flatMap((row, index) => state.group.values.has(row.id) ? [index] : [])
    : [...state.group.values].filter(index => index < columnCount());
}
const groupDirections = { up: ["row", -1], down: ["row", 1], left: ["column", -1], right: ["column", 1] };

function groupShift(axis, direction) {
  return shiftSelection(axis === "row" ? state.board.rows.length : columnCount(), groupIndices(axis), direction);
}
function selectedColumns() {
  const cell = findCell(state.selected);
  return cell ? [cell.index] : groupIndices("column");
}
function syncColumnLabelActions() {
  const columns = selectedColumns();
  const hasLabel = columns.some(index => state.board.column_labels[index]?.trim());
  $("#addColumnLabelBtn").disabled = columns.length !== 1 || hasLabel;
  $("#removeColumnLabelBtn").disabled = !hasLabel;
}
function syncSelection() {
  document.querySelectorAll(".board-cell").forEach(cell => {
    cell.classList.toggle("selected", cell.dataset.cell === state.selected);
    cell.classList.toggle("group-selected", state.group?.axis === "column" && state.group.values.has(Number(cell.dataset.cellColumn)));
  });
  document.querySelectorAll(".board-row").forEach(row => {
    row.classList.toggle("active-row", row.dataset.row === state.activeRow);
    row.classList.toggle("group-selected", state.group?.axis === "row" && state.group.values.has(row.dataset.row));
  });
  for (const button of document.querySelectorAll("[data-board-axis]")) {
    const { boardAxis, axisValue } = button.dataset;
    const value = boardAxis === "column" ? Number(axisValue) : axisValue;
    button.setAttribute("aria-pressed", String(state.group?.axis === boardAxis && state.group.values.has(value)));
  }
  for (const button of document.querySelectorAll("[data-group-move]")) {
    const [axis, direction] = groupDirections[button.dataset.groupMove];
    button.disabled = !groupShift(axis, direction);
  }
  const hasCell = Boolean(findCell(state.selected));
  for (const button of document.querySelectorAll('[data-command^="column-"], [data-command^="cell-"]')) button.disabled = !hasCell;
  document.querySelector('[data-command="row-remove"]').disabled = !activeRow();
  $("#addRowLabelBtn").disabled = !activeRow();
  $("#addCellCaptionBtn").disabled = !hasCell;
  syncColumnLabelActions();
}
function focusCell(editor = "") {
  if (!state.selected) return;
  const field = $(`[data-cell="${state.selected}"]${editor}`);
  if (field?.hasAttribute("data-cell-text")) {
    field.hidden = false;
    field.nextElementSibling.hidden = true;
  }
  field?.focus({ preventScroll: true });
}
function focusSelection() {
  if (state.group) {
    const { axis, values } = state.group;
    $(`[data-board-axis="${axis}"][data-axis-value="${[...values][0]}"]`)?.focus({ preventScroll: true });
  } else focusCell();
}
function closeCellChoices() {
  const cell = state.choosing && $(`[data-cell="${state.choosing}"]`);
  const choices = cell?.querySelector(".cell-choice");
  if (choices) {
    choices.hidden = true;
    cell.querySelector(".cell-empty").hidden = false;
  }
  state.choosing = null;
}
function canInsert(cells) {
  const count = state.board.rows.reduce((total, row) => total + row.cells.length, 0);
  if (count + cells <= 600) return true;
  showError(new Error("一个 Canvas 最多容纳 600 个格子"));
  return false;
}
function textSelection() {
  const target = state.textTarget;
  if (!target) return null;
  const item = target.kind === "row_label" ? state.board.rows.find(row => row.id === target.id) : findCell(target.id)?.cell;
  return item ? { ...target, item } : null;
}
function syncTextToolbar() {
  if (!state.board) return;
  const scope = $("#boardTextScope").value, target = textSelection();
  const kind = scope === "selected" ? target?.kind : scope;
  const valid = Boolean(kind);
  for (const element of document.querySelectorAll("#boardTextFont,#boardTextSize,[data-text-align]")) element.disabled = !valid;
  $("#boardTextSelection").textContent = scope !== "selected" ? "" : target ? ({row_label:"行标题",caption:"图片说明",text:"文字格子"})[kind] : "请先点击文字";
  if (!valid) return;
  const style = boardTextStyle(state.board, scope === "selected" ? target.item : null, kind);
  $("#boardTextFont").value = style.font_family; $("#boardTextSize").value = style.font_size;
  for (const button of document.querySelectorAll("[data-text-align]")) button.setAttribute("aria-pressed", String(button.dataset.textAlign === style.align));
}
function selectText(kind, id) {
  state.textTarget = {kind, id}; $("#boardTextScope").value = "selected"; syncTextToolbar();
}
function applyTextStyle(patch) {
  const scope = $("#boardTextScope").value, target = textSelection();
  if (scope === "selected" && !target) return;
  edit(() => {
    if (scope === "selected") target.item[`${target.kind}_style`] = { ...boardTextStyle(state.board, target.item, target.kind), ...patch };
    else {
      state.board.text_styles = { ...structuredClone(TEXT_DEFAULTS), ...state.board.text_styles };
      state.board.text_styles[scope] = { ...boardTextStyle(state.board, null, scope), ...patch };
      if (scope === "column_label") return;
      for (const row of state.board.rows) {
        if (scope === "row_label" && row.row_label_style) row.row_label_style = { ...row.row_label_style, ...patch };
        else if (scope !== "row_label") for (const cell of row.cells) {
          if (cell[`${scope}_style`]) cell[`${scope}_style`] = { ...cell[`${scope}_style`], ...patch };
        }
      }
    }
  });
}

function placeAsset(asset, target = state.selected, rowId = null) {
  const found = target && findCell(target);
  const row = state.board.rows.find(item => item.id === rowId) || activeRow() || state.board.rows.at(-1);
  if (!found && (!canInsert(1) || row?.cells.length >= 40)) {
    if (row?.cells.length >= 40) showError(new Error("一行最多容纳 40 个格子"));
    return false;
  }
  edit(() => {
    let cell = found?.cell;
    if (!cell) {
      if (!state.board.rows.length) state.board.rows.push(newRow(0));
      cell = emptyCell(); (row || state.board.rows.at(-1)).cells.push(cell);
    }
    Object.assign(cell, { kind: "image", url: asset.url, text: "", provenance: asset.provenance || {} });
    selectCell(cell.id);
  });
}
function moveCell(id, rowId, beforeId = null) {
  if (id === beforeId) return;
  const found = findCell(id), destination = state.board.rows.find(row => row.id === rowId);
  if (!found || !destination) return;
  if (found.row !== destination && destination.cells.length >= 40) { showError(new Error("一行最多容纳 40 个格子")); return; }
  edit(() => {
    found.row.cells.splice(found.index, 1);
    const index = beforeId ? destination.cells.findIndex(cell => cell.id === beforeId) : destination.cells.length;
    destination.cells.splice(index < 0 ? destination.cells.length : index, 0, found.cell);
    selectCell(id);
  });
}

function applyBoardCommand(command) {
  if (!state.board) return false;
  const found = findCell(state.selected), row = found?.row || activeRow();
  const rows = state.board.rows;
  if (command === "row-insert-before" || command === "row-insert-after") {
    const count = Math.max(1, row?.cells.length || 0);
    if (rows.length >= 60) { showError(new Error("一个 Canvas 最多容纳 60 行")); return false; }
    if (!canInsert(count)) return false;
    const index = row ? rows.indexOf(row) + Number(command === "row-insert-after") : command === "row-insert-before" ? 0 : rows.length;
    return edit(() => {
      const inserted = newRow(count);
      rows.splice(index, 0, inserted);
      selectCell(inserted.cells[Math.min(found?.index || 0, count - 1)].id);
    });
  }
  if (command === "row-remove") {
    if (!row) return false;
    const index = rows.indexOf(row);
    return edit(() => {
      rows.splice(index, 1);
      const next = rows[Math.min(index, rows.length - 1)];
      state.activeRow = next?.id || null;
      selectCell(next?.cells[Math.min(found?.index || 0, next.cells.length - 1)]?.id || null);
    });
  }
  if (!found) return false;
  const { index, cell } = found;
  if (command === "column-insert-before" || command === "column-insert-after") {
    const offset = index + Number(command === "column-insert-after");
    const affected = rows.filter(item => item.cells.length >= offset);
    if (affected.some(item => item.cells.length >= 40)) { showError(new Error("一行最多容纳 40 个格子")); return false; }
    if (!canInsert(affected.length)) return false;
    return edit(() => {
      const labels = columnLabels();
      labels.splice(offset, 0, "");
      state.board.column_labels = labels;
      for (const item of affected) item.cells.splice(offset, 0, emptyCell());
      selectCell(row.cells[offset].id);
    });
  }
  if (command === "column-remove" || command === "cell-remove") {
    return edit(() => {
      if (command === "column-remove") state.board.column_labels.splice(index, 1);
      for (const item of command === "column-remove" ? rows : [row]) item.cells.splice(index, 1);
      selectCell(row.cells[Math.min(index, row.cells.length - 1)]?.id || null);
    });
  }
  if (command === "cell-clear") return edit(() => {
    Object.assign(cell, { kind: "empty", url: "", text: "", provenance: {} });
  });
  return false;
}

function writeText() {
  if (!state.board) return;
  let cell = findCell(state.selected)?.cell;
  if (!cell) {
    const row = activeRow() || state.board.rows.at(-1);
    if (!canInsert(1)) return;
    if (row?.cells.length >= 40) { showError(new Error("一行最多容纳 40 个格子")); return; }
    edit(() => {
      if (!row) state.board.rows.push(newRow(0));
      cell = { ...emptyCell(), kind: "text" };
      (row || state.board.rows.at(-1)).cells.push(cell);
      selectCell(cell.id);
    });
  } else if (cell.kind !== "text") {
    edit(() => { Object.assign(cell, { kind: "text", url: "", text: "", provenance: {} }); });
  }
  focusCell(" textarea");
}

function copyCell() {
  if (state.group) {
    const { axis } = state.group;
    const indices = groupIndices(axis).sort((left, right) => left - right);
    const rows = state.board.rows;
    const selection = axis === "row" ? indices.map(index => rows[index])
      : rows.map(row => ({ cells: indices.map(index => row.cells[index] || emptyCell()) }));
    const labels = axis === "row" ? columnLabels() : indices.map(index => state.board.column_labels[index] || "");
    try { copyCanvasTable(axis, selection, labels); }
    catch (error) { showError(error); return false; }
    state.clipboard = null;
    return true;
  }
  const found = findCell(state.selected);
  if (!found) return false;
  clearCanvasTable();
  state.clipboard = structuredClone(found.cell);
  return true;
}

function pasteCell() {
  const transfer = readCanvasTable();
  if (transfer && state.board) return pasteCanvasTable(transfer);
  const found = findCell(state.selected);
  if (!found || !state.clipboard) return false;
  return edit(() => Object.assign(found.cell, structuredClone(state.clipboard), { id: found.cell.id }));
}

function pasteCanvasTable({ axis, rows: source, column_labels: sourceLabels = [] }) {
  const rows = state.board.rows;
  const copy = cell => {
    const fresh = emptyCell();
    return { ...fresh, ...cell, id: fresh.id };
  };
  let next, selection, labels;
  if (axis === "row") {
    const inserted = source.map(row => ({ ...newRow(0), ...row, id: uid(), cells: row.cells.map(copy) }));
    const selected = groupIndices("row"), anchor = activeRow();
    const position = selected.length ? Math.max(...selected) + 1 : anchor ? rows.indexOf(anchor) + 1 : rows.length;
    next = [...rows.slice(0, position), ...inserted, ...rows.slice(position)];
    selection = { axis, values: new Set(inserted.map(row => row.id)) };
    const width = Math.max(columnCount(), ...source.map(row => row.cells.length));
    labels = columnLabels(width).map((label, index) => label || sourceLabels[index] || "");
  } else {
    const anchor = findCell(state.selected)?.index ?? (groupIndices("column").length ? Math.max(...groupIndices("column")) : null);
    const position = anchor === null ? columnCount() : anchor + 1;
    const width = Math.max(...source.map(row => row.cells.length));
    if (!width) return false;
    if (position + width > 40) { showError(new Error("粘贴后会超过每行 40 个格子的容量")); return false; }
    next = Array.from({ length: Math.max(rows.length, source.length) }, (_, index) => {
      const row = rows[index] || newRow(0);
      const cells = row.cells.slice();
      if (index < source.length) {
        while (cells.length < position) cells.push(emptyCell());
        const copied = Array.from({ length: width }, (_, col) => copy(source[index].cells[col]));
        cells.splice(position, 0, ...copied);
      } else if (cells.length > position) {
        cells.splice(position, 0, ...Array.from({ length: width }, emptyCell));
      }
      return { ...row, cells };
    });
    selection = { axis, values: new Set(Array.from({ length: width }, (_, col) => position + col)) };
    labels = columnLabels();
    labels.splice(position, 0, ...Array.from({ length: width }, (_, col) => sourceLabels[col] || ""));
  }
  if (!canvasTableFits(next)) { showError(new Error("粘贴后会超过当前 Canvas 的容量")); return false; }
  return edit(() => { state.board.rows = next; state.board.column_labels = labels; setGroup(selection); });
}

function moveGroup(axis, direction) {
  const shift = groupShift(axis, direction);
  if (!shift) return false;
  const rows = state.board.rows;
  if (axis === "row") return edit(() => { state.board.rows = shift.order.map(index => rows[index]); });
  const next = rows.map(row => {
    const cells = shift.order.map(index => row.cells[index] || null);
    while (cells.length && !cells.at(-1)) cells.pop();
    return { ...row, cells: cells.map(cell => cell || emptyCell()) };
  });
  if (!canvasTableFits(next)) { showError(new Error("移动后会超过当前 Canvas 的容量")); return false; }
  const labels = shift.order.map(index => state.board.column_labels[index] || "");
  return edit(() => {
    state.board.rows = next;
    state.board.column_labels = labels;
    setGroup({ axis, values: new Set(shift.moved) });
  });
}

function moveSelected(rowDelta, columnDelta) {
  if (state.group) return moveGroup(state.group.axis, state.group.axis === "row" ? rowDelta : columnDelta);
  const found = findCell(state.selected);
  if (!found) return false;
  const { row, index, cell } = found;
  const destination = state.board.rows[state.board.rows.indexOf(row) + rowDelta];
  const target = index + columnDelta;
  if (!destination || target < 0 || (row === destination && target >= row.cells.length)) return false;
  const needed = Math.max(0, target + 1 - destination.cells.length);
  if (needed && !canInsert(needed)) return false;
  return edit(() => {
    const replaced = destination.cells[target] || emptyCell();
    while (destination.cells.length <= target) destination.cells.push(emptyCell());
    row.cells[index] = replaced;
    destination.cells[target] = cell;
    selectCell(cell.id);
  });
}

function undoBoard() {
  if (!state.undo.length) return false;
  Object.assign(state.board, state.undo.pop());
  state.choosing = null;
  state.openRowLabel = state.openCaption = null;
  if (!activeRow()) state.activeRow = null;
  selectCell(findCell(state.selected)?.cell.id || null);
  $("#boardTitle").value = state.board.title;
  $("#cellSize").value = state.board.cell_width;
  changed(); renderBoard();
  return true;
}

function openBoardTab(name) {
  for (const tab of document.querySelectorAll("[data-board-tab]")) {
    const active = tab.dataset.boardTab === name;
    tab.setAttribute("aria-selected", String(active));
    tab.tabIndex = active ? 0 : -1;
  }
  for (const panel of document.querySelectorAll("[data-board-panel]")) panel.hidden = panel.dataset.boardPanel !== name;
}

function syncTaskTools(cells) {
  const withBulb = cells.find(cell => state.bulbIds.has(cell.id));
  const tab = $("#boardTabTask");
  tab.hidden = !withBulb;
  if (tab.hidden && tab.getAttribute("aria-selected") === "true") openBoardTab("table");
  const style = bulbStyle(withBulb);
  $("#boardBulbColor").value = style.color;
  $("#boardBulbSize").value = String(style.size);
  $("#boardBulbColor").disabled = $("#boardBulbSize").disabled = !withBulb;
}
function rowImageRatio(row) {
  const ratios = row.cells.map(cell => cell.kind === "image" ? state.imageRatios.get(cell.url) : undefined).filter(Boolean);
  if (!ratios.length) return 1;
  // Balance the visible area of the narrowest and widest images while keeping a shared frame.
  const ratio = Math.sqrt(Math.min(...ratios) * Math.max(...ratios));
  return Math.max(0.6, Math.min(2.5, ratio));
}

async function showCellText(field) {
  const text = field.value;
  const source = findCell(field.dataset.cellText)?.cell.provenance || {};
  let prefix = "", original = text, chinese = "";
  if (source.role === "sample_text" && text === [source.prompt_prefix, source.prompt_original].filter(Boolean).join("\n").slice(0, 10000)) {
    ({ prompt_prefix: prefix, prompt_original: original, prompt_zh: chinese } = source);
  } else {
    const legacy = text.match(/^([\w.-]*[\d_][\w.-]*)\n([\s\S]+)$/);
    if (legacy) [, prefix, original] = legacy;
  }
  try {
    chinese ||= await chineseText(original);
    const fragment = !chinese && hasBoardMarkdown(text) ? await renderBoardMarkdown(text) : null;
    if (!field.isConnected || field.value !== text || document.activeElement === field) return;
    const preview = field.nextElementSibling;
    if (chinese && chinese !== original) {
      preview.innerHTML = (prefix ? `<strong>${escapeHtml(prefix)}</strong>` : "") + promptMarkup(original, chinese);
    } else if (fragment) {
      preview.replaceChildren(fragment.cloneNode(true));
    } else {
      return;
    }
    preview.hidden = false;
    field.hidden = true;
  } catch { /* Keep the editable Markdown source available if preview fails. */ }
}

function renderBoard() {
  const version = ++renderVersion;
  const cells = state.board.rows.flatMap(row => row.cells);
  if (!cells.some(cell => cell.id === state.choosing && cell.kind === "empty")) state.choosing = null;
  syncTaskTools(cells);
  $("#boardRows").style.setProperty("--cell-width", `${state.board.cell_width}px`);
  $("#undoBoardBtn").disabled = !state.undo.length;
  const ruler = `<div class="board-column-ruler">${columnLabels().map((label, index) =>
    `<div class="board-column-heading">
      <button class="board-axis-button" type="button" data-board-axis="column" data-axis-value="${index}" aria-label="选择第 ${index + 1} 列" title="选中整列，Ctrl 多选">${index + 1}</button>
      <input data-column-label="${index}" style="${escapeHtml(boardTextCSS(state.board, null, "column_label"))}" aria-label="第 ${index + 1} 列列名" placeholder="列名" maxlength="120" value="${escapeHtml(label)}" ${label.trim() ? "" : "hidden"} />
    </div>`).join("")}</div>`;
  const rows = state.board.rows.map((row, index) => `<section class="board-row" data-row="${row.id}" style="--row-image-ratio:${rowImageRatio(row)}">
    <button class="board-axis-button board-row-axis" type="button" data-board-axis="row" data-axis-value="${row.id}" aria-label="选择第 ${index + 1} 行" title="选中整行，Ctrl 多选">${index + 1}</button>
    ${rowLabelMarkup(row, index, { css: escapeHtml(boardTextCSS(state.board, row, "row_label")), text: escapeHtml(row.label) }, Boolean(row.label.trim() || state.openRowLabel === row.id))}
    <div class="row-cells">${row.cells.map((cell, column) => `<article class="board-cell ${state.selected === cell.id ? "selected" : ""}" data-cell="${cell.id}" data-cell-column="${column}" tabindex="0" aria-label="${escapeHtml(cell.caption || "空格子")}">
      <div class="cell-toolbar"><button type="button" class="cell-drag" draggable="true" title="拖动格子" aria-label="拖动格子">⠿</button></div>
      <div class="cell-visual">${cell.kind === "image" ? `<img src="${escapeHtml(displayImageUrl(cell.url))}" ${cell.url.endsWith(".svg") ? 'data-bulb-source="true"' : ''} data-action="preview" alt="${escapeHtml(cell.caption || "画布图片")}" draggable="false" loading="lazy" />` : cell.kind === "text" ? `<textarea class="cell-text" style="${escapeHtml(boardTextCSS(state.board, cell, "text"))}" data-cell-text="${cell.id}" aria-label="文字内容" rows="1" maxlength="10000">${escapeHtml(cell.text)}</textarea><div class="cell-markdown canvas-markdown" style="${escapeHtml(boardTextCSS(state.board, cell, "text"))}" data-action="edit-markdown" tabindex="0" title="点击编辑 Markdown" hidden></div>` : `<button type="button" class="cell-empty" data-action="choose" aria-label="添加格子内容" ${state.choosing === cell.id ? "hidden" : ""}>＋</button>
      <div class="cell-choice" ${state.choosing === cell.id ? "" : "hidden"}><button type="button" data-action="choose-image">选图</button><button type="button" data-action="choose-text">写文字</button></div>`}</div>
      <input class="cell-caption" style="${escapeHtml(boardTextCSS(state.board, cell, "caption"))}" data-cell-caption="${cell.id}" aria-label="格子标题" maxlength="500" value="${escapeHtml(cell.caption)}" ${cell.caption.trim() || state.openCaption === cell.id ? "" : "hidden"} />
    </article>`).join("")}<button type="button" class="row-add-cell" data-action="cell-add" title="给这一行增加格子" aria-label="给第 ${index + 1} 行增加格子">＋</button></div></section>`).join("");
  $("#boardRows").innerHTML = ruler + (rows || '<p class="board-hint">画布是空的，从「表格编辑」添加行。</p>');
  for (const field of $("#boardRows").querySelectorAll("[data-cell-text]")) showCellText(field);
  applyBoardBulbStyles($("#boardRows"), cells, showError).then(ids => {
    if (version !== renderVersion) return;
    state.bulbIds = new Set(ids.filter(Boolean));
    syncTaskTools(cells);
  });
  syncSelection();
  syncTextToolbar();
}

function renderMethodFilters() {
  const benchmark = $("#assetBenchmark").value, input = $("#assetKind").value === "input";
  const catalog = state.catalog;
  const byBenchmark = input ? catalog.input_methods_by_benchmark : catalog.methods_by_benchmark;
  const methods = benchmark && byBenchmark ? byBenchmark[benchmark] || [] : (input ? catalog.input_methods : catalog.methods) || catalog.methods;
  const pipelineSelect = $("#assetPipeline"), previousPipeline = pipelineSelect.value;
  pipelineSelect.innerHTML = '<option value="">全部方法</option>' + methods.map(item => `<option value="${escapeHtml(item.pipeline)}">${escapeHtml(item.pipeline)}</option>`).join("");
  pipelineSelect.value = methods.some(item => item.pipeline === previousPipeline) ? previousPipeline : "";
  const filtered = methods.filter(item => !pipelineSelect.value || item.pipeline === pipelineSelect.value);
  for (const [id, key, label] of [["assetConfig", "configs", "全部配置 / 消融"], ["assetRun", "runs", "全部批次"]]) {
    const previous = $("#" + id).value;
    const values = [...new Set(filtered.flatMap(item => item[key]))];
    $("#" + id).innerHTML = `<option value="">${label}</option>` + values.map(value => `<option value="${escapeHtml(value)}">${escapeHtml(value)}</option>`).join("");
    $("#" + id).value = values.includes(previous) ? previous : "";
  }
}
function renderAssetBenchmarks() {
  const benchmark = $("#assetBenchmark").value;
  const entries = state.catalog.benchmarks.filter(item => !item.error);
  const { items } = buildBenchmarkFolders(entries, benchmarkDirectory.state);
  const visible = [...items].filter(([, item]) => !item.hidden);
  $("#assetBenchmark").innerHTML = '<option value="">全部 Benchmark</option>' + visible.map(([id, item]) =>
    `<option value="${escapeHtml(id)}">${escapeHtml(item.label)}</option>`).join("");
  $("#assetBenchmark").value = items.get(benchmark)?.hidden === false ? benchmark : "";
  renderAssetFolders(entries, $("#assetBenchmark").value);
  return benchmark !== $("#assetBenchmark").value;
}
async function loadCatalog() {
  state.catalog = await api("/api/canvas/catalog");
  renderAssetBenchmarks();
  renderMethodFilters(); await loadAssets();
}
async function loadAssets() {
  const request = ++state.assetRequest;
  $("#assetStatus").textContent = "加载中…";
  const kind = $("#assetKind").value;
  $("#methodFilters").classList.toggle("hidden", kind === "benchmark");
  try {
    const params = new URLSearchParams({ kind, benchmark: $("#assetBenchmark").value, pipeline: $("#assetPipeline").value,
      config: $("#assetConfig").value, run: $("#assetRun").value, query: $("#assetQuery").value, page: state.assetPage });
    const data = await api(`/api/canvas/assets?${params}`);
    if (request !== state.assetRequest) return;
    state.assets = data.assets; state.assetPage = data.page; state.assetPages = data.pages;
    $("#assetStatus").textContent = kind === "benchmark" && !$("#assetBenchmark").value ? "" : `${data.total} 张图片`;
    $("#assetList").innerHTML = data.assets.map((asset, index) => `<button class="asset-item" data-asset="${index}" draggable="true" title="${escapeHtml(asset.caption + '\n' + (asset.provenance.run_id || '') + '\n' + (asset.provenance.prompt || ''))}"><img src="${escapeHtml(asset.url)}" alt="${escapeHtml(asset.caption)}" loading="lazy" draggable="false" /><span>${escapeHtml(asset.caption)}</span></button>`).join("");
    $("#assetPage").textContent = `${data.page} / ${data.pages}`;
    $("#prevAssetsBtn").disabled = data.page <= 1; $("#nextAssetsBtn").disabled = data.page >= data.pages;
  } catch (error) { if (request === state.assetRequest) { $("#assetStatus").textContent = "图片加载失败，可点击刷新重试"; showError(error); } }
}

async function uploadFiles(files, target = state.selected, rowId = null) {
  const boardId = state.board.id;
  const destinationRow = rowId || findCell(target)?.row.id || activeRow()?.id || state.board.rows.at(-1)?.id;
  for (const [index, file] of [...files].entries()) {
    const form = new FormData(); form.append("file", file);
    const response = await fetch("/api/uploads", { method: "POST", body: form });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "上传失败");
    if (state.board?.id !== boardId) throw new Error("上传期间已切换画布，请在当前画布重新选择图片");
    placeAsset({ url: data.url, caption: file.name, provenance: { role: "upload", filename: file.name } }, index === 0 ? target : null, destinationRow);
  }
}
const handle = action => (...args) => Promise.resolve().then(() => action(...args)).catch(showError);
async function selectBoard(id) {
  if (state.board?.id === id) return;
  // A conflict belongs to the current board; keep its draft without trapping navigation.
  if (!(await saveBoard()) && !stash()) { renderBoardList(); return; }
  await openBoard(id);
}
async function renameBoard(id, title) {
  if (state.board?.id === id) {
    state.board.title = title;
    $("#boardTitle").value = title;
    changed();
    if (!(await saveBoard())) throw new Error("画布名称保存失败");
    if (state.board.id !== id) throw new Error("原画布已在其他页面更新，名称已保存到恢复副本，请重新打开原画布后重命名");
    return;
  }
  const path = `/api/canvas/boards/${encodeURIComponent(id)}`;
  const board = await api(path);
  const updated = await api(path, { ...board, title }, "PUT");
  state.boards = state.boards.map(item => item.id === id ? updated : item);
  renderBoardList();
}
$("#boardSelect").onchange = handle(event => selectBoard(event.target.value));
$("#newBoardBtn").onclick = handle(() => createBoard());
$("#copyBoardBtn").onclick = handle(() => createBoard(true));
$("#saveBoardBtn").onclick = handle(saveBoard);
$("#deleteBoardBtn").onclick = handle(async () => {
  if (!state.board || deletingBoard) return;
  const id = state.board.id;
  if (!confirm(`删除画布“${state.board.title}”？这张画布的修改也会删除，原始图片和生成结果会保留。`)) return;
  deletingBoard = true;
  clearTimeout(saveTimer);
  syncBoardControls();
  showSaveStatus(false, "正在删除画布…");
  try {
    if (saving) await saving;
    if (state.board.id !== id) throw new Error("原画布已在其他页面更新，请重新选择后删除。");
    let updated;
    try {
      updated = await api(`/api/canvas/boards/${id}?revision=${state.board.revision}`, {}, "DELETE");
    } catch (error) {
      if (error.status !== 404) throw error;
    }
    state.board = null;
    state.dirty = false;
    $("#boardTitle").value = "";
    $("#boardRows").replaceChildren();
    state.boards = updated?.boards ?? state.boards.filter(board => board.id !== id);
    showSaveStatus(false, "正在切换画布…");
    renderBoardList();
    try { localStorage.removeItem(draftKey(id)); } catch {}
    if (!updated?.boards) {
      try {
        state.boards = (await api("/api/canvas/boards")).boards;
        renderBoardList();
      } catch { /* The locally updated list is still usable. */ }
    }
    if (state.boards.length) await openBoard(state.boards[0].id, updated?.next_board);
    else await createBoard();
  } finally {
    deletingBoard = false;
    syncBoardControls();
    if (state.board) {
      showSaveStatus(!state.dirty, state.dirty ? "等待自动保存…" : "已保存到服务器");
      if (state.dirty) saveTimer = setTimeout(saveBoard, 800);
    }
  }
});
$("#boardTitle").oninput = () => { state.board.title = $("#boardTitle").value.trim() || "未命名 Canvas"; changed(); };
$("#cellSize").oninput = () => { state.board.cell_width = Number($("#cellSize").value); $("#boardRows").style.setProperty("--cell-width", `${state.board.cell_width}px`); changed(); };
for (const id of ["boardBulbColor", "boardBulbSize"]) $("#" + id).onchange = () => {
  const color = $("#boardBulbColor").value, size = $("#boardBulbSize").value;
  clearBulbImageCache();
  edit(() => {
    for (const cell of state.board.rows.flatMap(row => row.cells)) {
      if (state.bulbIds.has(cell.id)) {
        cell.provenance = { ...cell.provenance, bulb_color: color, bulb_size: size };
      }
    }
  });
};
$("#boardTextScope").onchange = syncTextToolbar;
$("#boardTextFont").innerHTML = Object.entries(BOARD_FONTS).map(([key, font]) => `<option value="${key}">${font.label}</option>`).join("");
$("#boardTextFont").onchange = () => applyTextStyle({font_family: $("#boardTextFont").value});
$("#boardTextSize").onchange = () => {
  const size = Number($("#boardTextSize").value);
  if (!Number.isInteger(size) || size < 8 || size > 72) { syncTextToolbar(); return; }
  applyTextStyle({font_size: size});
};
for (const button of document.querySelectorAll("[data-text-align]")) button.onclick = () => applyTextStyle({align: button.dataset.textAlign});
$(".board-ribbon-tabs").addEventListener("click", event => {
  const tab = event.target.closest("[data-board-tab]");
  if (tab) openBoardTab(tab.dataset.boardTab);
});
$(".board-ribbon-tabs").addEventListener("keydown", event => {
  const tab = event.target.closest("[data-board-tab]");
  if (!tab || !["ArrowLeft", "ArrowRight"].includes(event.key)) return;
  event.preventDefault();
  const tabs = [...document.querySelectorAll("[data-board-tab]:not([hidden])")];
  const index = (tabs.indexOf(tab) + (event.key === "ArrowLeft" ? -1 : 1) + tabs.length) % tabs.length;
  openBoardTab(tabs[index].dataset.boardTab);
  tabs[index].focus();
});
$(".board-ribbon").addEventListener("click", event => {
  const button = event.target.closest("[data-command]");
  if (button) applyBoardCommand(button.dataset.command);
  const move = event.target.closest("[data-group-move]");
  if (move && moveGroup(...groupDirections[move.dataset.groupMove])) focusSelection();
});
$("#addColumnLabelBtn").onclick = () => {
  const field = $(`[data-column-label="${selectedColumns()[0]}"]`);
  if (!field) return;
  field.hidden = false;
  field.focus();
};
$("#removeColumnLabelBtn").onclick = () => {
  const columns = selectedColumns();
  if (edit(() => {
    const labels = columnLabels();
    for (const index of columns) labels[index] = "";
    state.board.column_labels = labels;
  })) focusSelection();
};
$("#addTextBtn").onclick = writeText;
$("#addRowLabelBtn").onclick = () => {
  const row = activeRow();
  if (!row) return;
  state.openRowLabel = row.id;
  const field = $(`[data-row-label="${row.id}"]`);
  field.closest(".row-heading").hidden = false;
  field.focus();
};
$("#addCellCaptionBtn").onclick = () => {
  const cell = findCell(state.selected)?.cell;
  if (!cell) return;
  state.openCaption = cell.id;
  const field = $(`[data-cell-caption="${cell.id}"]`);
  field.hidden = false;
  field.focus();
};
$("#undoBoardBtn").onclick = undoBoard;
$("#pasteCanvasBtn").onclick = () => {
  const transfer = readCanvasTable();
  if (!transfer) { showError(new Error("请先在结果对比或 Canvas 中复制行列")); return; }
  if (pasteCanvasTable(transfer)) focusSelection();
};
$("#uploadBoardBtn").onclick = () => $("#boardUpload").click();
$("#boardUpload").onchange = handle(async event => { const files = [...event.target.files]; event.target.value = ""; await uploadFiles(files); });

const shortcutActions = {
  copy: copyCell, paste: pasteCell, undo: undoBoard,
  left: () => moveSelected(0, -1), right: () => moveSelected(0, 1),
  up: () => moveSelected(-1, 0), down: () => moveSelected(1, 0),
  "row-insert-after": () => applyBoardCommand("row-insert-after"),
  "row-remove": () => applyBoardCommand("row-remove"),
};
mountBoardShortcuts(Object.fromEntries(Object.entries(shortcutActions).map(([name, action]) => [name, () => {
  if (!state.board || deletingBoard || !action()) return false;
  if (name !== "copy") focusSelection();
  return true;
}])));

mountRowLabelGestures($("#boardRows"), id => state.board?.rows.find(row => row.id === id), (id, box) => {
  const row = state.board?.rows.find(row => row.id === id);
  if (row) edit(() => { row.label_box = box; }, false);
});
$("#boardRows").addEventListener("load", event => {
  const image = event.target;
  if (!(image instanceof HTMLImageElement) || !image.naturalHeight) return;
  const found = findCell(image.closest("[data-cell]")?.dataset.cell);
  if (!found) return;
  state.imageRatios.set(found.cell.url, image.naturalWidth / image.naturalHeight);
  image.closest("[data-row]").style.setProperty("--row-image-ratio", rowImageRatio(found.row));
}, true);
$("#boardRows").addEventListener("focusin", event => {
  editedField = null;
  const cell = event.target.closest("[data-cell]"); if (cell) selectCell(cell.dataset.cell);
  if (event.target.hasAttribute("data-column-label")) {
    setGroup({ axis: "column", values: new Set([Number(event.target.dataset.columnLabel)]) });
  } else if (event.target.dataset.rowLabel) {
    state.activeRow = event.target.dataset.rowLabel;
    selectCell(null);
    selectText("row_label", event.target.dataset.rowLabel);
  }
  else if (event.target.dataset.cellCaption) selectText("caption", event.target.dataset.cellCaption);
  else if (event.target.dataset.cellText) selectText("text", event.target.dataset.cellText);
});
$("#boardRows").addEventListener("keydown", event => {
  if (event.target.dataset.action === "edit-markdown" && (event.key === "Enter" || event.key === " ")) {
    event.preventDefault();
    focusCell(" textarea");
    return;
  }
  if (event.key === "Enter" && !event.isComposing && event.target.hasAttribute("data-column-label")) {
    event.preventDefault();
    focusSelection();
    return;
  }
  if (event.key !== "Escape" || !event.target.matches("input,textarea")) return;
  event.preventDefault();
  if (state.selected) focusCell(); else event.target.blur();
});
$("#boardRows").addEventListener("input", event => {
  const target = event.target;
  if (!target.matches("[data-column-label],[data-row-label],[data-cell-caption],[data-cell-text]")) return;
  if (editedField !== target) { checkpoint(); editedField = target; }
  if (target.hasAttribute("data-column-label")) {
    state.board.column_labels = columnLabels();
    state.board.column_labels[Number(target.dataset.columnLabel)] = target.value.trim();
    syncColumnLabelActions();
  }
  else if (target.dataset.rowLabel) state.board.rows.find(row => row.id === target.dataset.rowLabel).label = target.value;
  else if (target.dataset.cellCaption) findCell(target.dataset.cellCaption).cell.caption = target.value;
  else if (target.dataset.cellText) findCell(target.dataset.cellText).cell.text = target.value;
  else return;
  changed();
});
$("#boardRows").addEventListener("focusout", event => {
  const field = event.target;
  if (field.hasAttribute("data-column-label")) {
    field.value = field.value.trim();
    field.hidden = !field.value;
  }
  else if (field.dataset.rowLabel) {
    state.openRowLabel = null;
    if (!field.value.trim()) field.closest(".row-heading").hidden = true;
  } else if (field.dataset.cellCaption) {
    state.openCaption = null;
    if (!field.value.trim()) field.hidden = true;
  } else if (field.dataset.cellText) showCellText(field);
});
$("#boardRows").addEventListener("click", event => {
  const selector = event.target.closest("[data-board-axis]");
  if (selector) {
    const { boardAxis, axisValue } = selector.dataset;
    setGroup(toggleSelection(state.group, boardAxis, boardAxis === "column" ? Number(axisValue) : axisValue,
      event.ctrlKey || event.metaKey));
    return;
  }
  const cellElement = event.target.closest("[data-cell]"), rowElement = event.target.closest("[data-row]");
  if (cellElement) selectCell(cellElement.dataset.cell);
  else if (rowElement) { state.activeRow = rowElement.dataset.row; selectCell(null); }
  const action = event.target.closest("[data-action]")?.dataset.action;
  if (!action || !rowElement) return;
  const row = state.board.rows.find(item => item.id === rowElement.dataset.row), found = cellElement ? findCell(cellElement.dataset.cell) : null;
  if (action === "choose") {
    state.choosing = found.cell.id;
    cellElement.querySelector(".cell-empty").hidden = true;
    cellElement.querySelector(".cell-choice").hidden = false;
    cellElement.querySelector(".cell-choice button").focus();
    return;
  }
  if (action === "choose-image") { closeCellChoices(); $("#assetQuery").focus(); return; }
  if (action === "choose-text") { closeCellChoices(); writeText(); return; }
  if (action === "edit-markdown") {
    if (!event.target.closest("a, .display-prompt-original")) focusCell(" textarea");
    return;
  }
  if (action === "preview") {
    const cell = found.cell, dialog = $("#boardImageDialog"), details = $("#boardImageDetails");
    const preview = Symbol();
    dialog.preview = preview;
    $("#boardLargeImage").src = displayImageUrl(cell.url);
    bulbImageUrl(cell.url, bulbStyle(cell)).then(url => { if (dialog.open && dialog.preview === preview) $("#boardLargeImage").src = url; }).catch(showError);
    details.innerHTML = imageDetails(cell);
    translatePrompts(details);
    dialog.showModal();
    if (cell.url.startsWith("/files/output/gen/") && !cell.provenance?.generation_prompt) {
      api(`/api/canvas/image-prompt?${new URLSearchParams({ url: cell.url })}`).then(record => {
        if (!dialog.open || dialog.preview !== preview || !record.generation_prompt) return;
        details.innerHTML = imageDetails(cell, record);
        translatePrompts(details);
      }).catch(() => {});
    }
    return;
  }
  if (action === "cell-add" && canInsert(1)) {
    if (row.cells.length >= 40) { showError(new Error("一行最多容纳 40 个格子")); return; }
    edit(() => { const cell = emptyCell(); row.cells.push(cell); selectCell(cell.id); });
    focusCell();
  }
});
$("#closeBoardImageBtn").onclick = () => $("#boardImageDialog").close();
$("#assetList").onclick = event => { const item = event.target.closest("[data-asset]"); if (item) placeAsset(state.assets[Number(item.dataset.asset)]); };
document.addEventListener("dragstart", event => {
  const asset = event.target.closest("[data-asset]"), cell = event.target.closest(".cell-drag");
  if (!asset && !cell) return;
  dragData = asset ? { asset: state.assets[Number(asset.dataset.asset)] } : { cell: cell.closest("[data-cell]").dataset.cell };
  event.dataTransfer.setData("application/x-canvas-board", JSON.stringify(dragData));
  event.dataTransfer.effectAllowed = asset ? "copy" : "move";
});
document.addEventListener("dragend", () => { dragData = null; document.querySelectorAll(".drag-over").forEach(el => el.classList.remove("drag-over")); });
$("#boardRows").addEventListener("dragover", event => {
  const target = event.target.closest("[data-cell],.row-add-cell");
  if (target && (dragData || [...event.dataTransfer.types].includes("Files"))) { event.preventDefault(); target.classList.add("drag-over"); }
});
$("#boardRows").addEventListener("dragleave", event => event.target.closest("[data-cell],.row-add-cell")?.classList.remove("drag-over"));
$("#boardRows").addEventListener("drop", event => {
  event.preventDefault();
  const target = event.target.closest("[data-cell],.row-add-cell");
  if (!target) return;
  const rowId = target.closest("[data-row]").dataset.row, targetId = target.dataset.cell || null;
  target.classList.remove("drag-over");
  if (event.dataTransfer.files.length) { uploadFiles([...event.dataTransfer.files], targetId, rowId).catch(showError); return; }
  if (dragData?.cell) moveCell(dragData.cell, rowId, targetId);
  else if (dragData?.asset) placeAsset(dragData.asset, targetId, rowId);
  dragData = null;
});
for (const id of ["assetKind", "assetBenchmark", "assetPipeline", "assetConfig", "assetRun"]) {
  $("#" + id).onchange = () => {
    state.assetPage = 1;
    if (id === "assetBenchmark") renderAssetBenchmarks();
    if (["assetKind", "assetBenchmark", "assetPipeline"].includes(id)) renderMethodFilters();
    loadAssets();
  };
}
$("#assetQuery").oninput = () => { clearTimeout(searchTimer); searchTimer = setTimeout(() => { state.assetPage = 1; loadAssets(); }, 200); };
$("#prevAssetsBtn").onclick = () => { state.assetPage--; loadAssets(); };
$("#nextAssetsBtn").onclick = () => { state.assetPage++; loadAssets(); };
$("#refreshAssetsBtn").onclick = handle(loadCatalog);
window.addEventListener("online", () => { if (state.dirty) saveBoard(); });
document.addEventListener("visibilitychange", () => { if (document.hidden && state.dirty) saveBoard(); });
window.addEventListener("beforeunload", event => { if (state.dirty) { stash(); event.preventDefault(); event.returnValue = ""; } });
mountBoardExport(layout, (id, text) => {
  const found = findCell(id);
  if (!found || !["empty", "text"].includes(found.cell.kind)) return;
  edit(() => {
    if (found.cell.kind === "empty") found.cell.text_style = { ...boardTextStyle(state.board, found.cell, "text"), align: "center" };
    found.cell.kind = text ? "text" : "empty"; found.cell.text = text;
  });
});

const benchmarkDirectory = folderDirectory("benchmark");
const renderBoardFolders = mountFolderBrowser($("#boardFolderButton"), $("#boardFolderMenu"), {
  directory: folderDirectory("canvas"), buildTree: buildFolderTree,
  select: handle(selectBoard), renameEntry: renameBoard,
});
const renderAssetFolders = mountFolderBrowser($("#assetFolderButton"), $("#assetFolderMenu"), {
  directory: benchmarkDirectory, buildTree: buildBenchmarkFolders,
  select(id) {
    const field = $("#assetBenchmark");
    field.value = id;
    field.dispatchEvent(new Event("change"));
  },
});
benchmarkDirectory.subscribe(() => {
  if (renderAssetBenchmarks()) {
    state.assetPage = 1;
    loadAssets();
  }
});

syncBoardControls();
try {
  state.boards = (await api("/api/canvas/boards")).boards;
  const wanted = location.hash.slice(1) || localStorage.getItem("canvas-board-current");
  if (state.boards.length) await openBoard(state.boards.some(board => board.id === wanted) ? wanted : state.boards[0].id);
  else await createBoard();
  await loadCatalog();
} catch (error) { showError(error); showSaveStatus(false, "加载失败"); }
