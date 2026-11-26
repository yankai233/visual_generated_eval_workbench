import { mountAuxiliaryWindow } from "./auxiliary-window.js?v=4";
import { mountBoardExport } from "./canvas-board-export.js?v=11";
import { copyCanvasTable } from "./canvas-board-transfer.js?v=1";
import { toggleSelection } from "./canvas-board-groups.js?v=1";
import { mountEvaluationDialog } from "./comparison-evaluation.js?v=3";
import { mountComparisonSources } from "./comparison-sources.js?v=2";

const $ = (selector) => document.querySelector(selector);
const matrix = $("#matrixViewport");
const escapeHtml = (value) => String(value ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#039;");
const state = { catalog: { sources: [], pipeline_labels: {} }, sourceId: "", columns: [], rows: [], page: 1, total: 0, selected: null, samples: [], sampleDraft: new Set(), groupRecords: [], groupDraft: new Set(), requestId: 0 };
const presentationKey = "workbench.compare.presentation.v1";
const presentation = { sampleLayout: "combined", showGt: true, onlyCommon: false, titles: {}, layouts: {}, source: "" };
try {
  const saved = JSON.parse(localStorage.getItem(presentationKey)) || {};
  if (saved.sampleLayout === "split") presentation.sampleLayout = "split";
  if (typeof saved.showGt === "boolean") presentation.showGt = saved.showGt;
  if (typeof saved.onlyCommon === "boolean") presentation.onlyCommon = saved.onlyCommon;
  if (saved.titles && typeof saved.titles === "object") presentation.titles = saved.titles;
  if (saved.layouts && typeof saved.layouts === "object") presentation.layouts = saved.layouts;
  if (typeof saved.source === "string") presentation.source = saved.source;
} catch {}
let columnSequence = 0;
let columnDrag = null;
let importingCanvas = false;
let copySelection = null, copyingCanvas = false;

function savePresentation() {
  try { localStorage.setItem(presentationKey, JSON.stringify(presentation)); } catch {}
}

async function api(url, payload) {
  const response = await fetch(url, payload === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "请求失败");
  return data;
}

function showError(error) {
  $("#compareError").textContent = error?.message || String(error);
  $("#compareError").classList.remove("hidden");
}

function currentSource() {
  return state.catalog.sources.find((source) => source.id === state.sourceId);
}

function columnLayout() {
  const source = currentSource()?.id;
  return source ? (presentation.layouts[source] ??= { columns: [], order: [] }) : null;
}

function currentColumnOrder(layout) {
  // Keep the position of optional columns when they are temporarily hidden.
  const available = ["inputs", "gt", ...state.columns.map((column) => `model:${column.id}`)];
  return [...new Set([...layout.order.filter((key) => available.includes(key)), ...available])];
}

function applyColumnOrder(table, order) {
  for (const row of table.rows) {
    const cells = new Map(Array.from(row.cells, (cell) => [cell.dataset.orderKey, cell]));
    let next = row.cells[1];
    for (const key of order) {
      const cell = cells.get(key);
      if (!cell) continue;
      if (cell !== next) {
        if (row.moveBefore) row.moveBefore(cell, next || null);
        else row.insertBefore(cell, next || null);
      }
      next = cell.nextElementSibling;
    }
  }
}

function moveColumn(table, sourceKey, targetKey) {
  const layout = columnLayout();
  if (!layout || table.dataset.source !== currentSource().id || sourceKey === targetKey) return;
  const order = currentColumnOrder(layout);
  const from = order.indexOf(sourceKey);
  const to = order.indexOf(targetKey);
  if (from < 0 || to < 0) return;
  order.splice(from, 1);
  order.splice(to, 0, sourceKey);
  layout.order = order;
  applyColumnOrder(table, order);
  savePresentation();
}

function updateColumnDragTarget() {
  const drag = columnDrag;
  const cell = document.elementFromPoint(drag.x, drag.y)?.closest("[data-order-key]");
  const target = cell?.closest("table") === drag.table
    ? Array.from(drag.header.parentElement.cells).find((header) => header.dataset.orderKey === cell.dataset.orderKey)
    : null;
  drag.target?.classList.remove("column-drop-before", "column-drop-after");
  drag.target = target !== drag.header ? target : null;
  if (drag.target) {
    drag.target.classList.add(drag.header.cellIndex < drag.target.cellIndex ? "column-drop-after" : "column-drop-before");
  }
}

function columnDragFrame() {
  const drag = columnDrag;
  drag.frame = null;
  const { left, right, top, bottom } = matrix.getBoundingClientRect();
  const previous = matrix.scrollLeft;
  if (drag.x >= left && drag.x <= right && drag.y >= top && drag.y <= bottom) {
    if (drag.x < left + 42) matrix.scrollLeft -= 16;
    else if (drag.x > right - 42) matrix.scrollLeft += 16;
  }
  updateColumnDragTarget();
  if (matrix.scrollLeft !== previous) drag.frame = requestAnimationFrame(columnDragFrame);
}

function finishColumnDrag() {
  const drag = columnDrag;
  if (!drag) return;
  columnDrag = null;
  if (drag.frame !== null) cancelAnimationFrame(drag.frame);
  drag.target?.classList.remove("column-drop-before", "column-drop-after");
  drag.header.classList.remove("column-dragging");
  matrix.classList.remove("is-dragging-column");
  if (drag.handle.hasPointerCapture(drag.pointerId)) drag.handle.releasePointerCapture(drag.pointerId);
}

function label(pipeline) {
  return state.catalog.pipeline_labels[pipeline] || pipeline;
}

function dateLabel(value) {
  return String(value).replace(/(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2}).*/, "$1-$2-$3 $4:$5:$6");
}

function durationLabel(value) {
  const seconds = Number(value);
  if (!Number.isFinite(seconds) || seconds < 0) return "未记录";
  if (seconds >= 60) {
    const minutes = Math.floor(seconds / 60);
    return `${minutes}分 ${String((seconds % 60).toFixed(1)).padStart(4, "0")}秒`;
  }
  return `${seconds.toFixed(seconds >= 10 ? 1 : 2)} 秒`;
}

function methods() {
  return currentSource()?.methods || [];
}

function renderSubsetFilters(keep = false) {
  let groupValue = keep ? $("#subsetGroupSelect").value : "";
  const subsetValue = keep ? $("#subsetSelect").value : "";
  const datasets = currentSource()?.subsets || [];
  const groups = new Map();
  const memberships = item => [{ id: item.group, label: item.group_label }, ...(item.aliases || [])];
  datasets.forEach(item => {
    memberships(item).forEach(membership => {
      const group = groups.get(membership.id) || { label: membership.label, count: 0 };
      group.count += item.sample_count; groups.set(membership.id, group);
    });
  });
  $("#subsetGroupField").classList.toggle("hidden", groups.size <= 1);
  if (groups.size === 1) groupValue = groups.keys().next().value;
  $("#subsetGroupSelect").innerHTML = '<option value="">全部子集</option>' + [...groups].map(([id, group]) => `<option value="${escapeHtml(id)}">${escapeHtml(group.label)} · ${group.count}</option>`).join("");
  $("#subsetGroupSelect").value = groups.has(groupValue) ? groupValue : "";
  const children = datasets.filter(item => memberships(item).some(group => group.id === $("#subsetGroupSelect").value));
  $("#subsetField").classList.toggle("hidden", children.length <= 1);
  $("#subsetSelect").innerHTML = '<option value="">全部测试集</option>' + children.map(item => `<option value="${escapeHtml(item.id)}">${escapeHtml(item.label)} · ${item.sample_count}</option>`).join("");
  $("#subsetSelect").value = children.length > 1 && children.some(item => item.id === subsetValue) ? subsetValue : "";
}

function subsetFilters() {
  return { subset_group: $("#subsetGroupSelect").value, subset: $("#subsetSelect").value };
}

function renderColumns() {
  $("#methodColumns").innerHTML = state.columns.map((column, index) => {
    const method = methods().find((item) => item.pipeline === column.pipeline);
    if (column.config_name && !method.configs.includes(column.config_name)) column.config_name = null;
    const options = methods().map((item) => `<option value="${escapeHtml(item.pipeline)}" ${column.pipeline === item.pipeline ? "selected" : ""}>${escapeHtml(label(item.pipeline))}</option>`).join("");
    const configs = (method?.configs || []).map((config) => `<option value="${escapeHtml(config)}" ${column.config_name === config ? "selected" : ""}>${escapeHtml(config)}</option>`).join("");
    const runs = (method?.runs || []).filter((run) => !column.config_name || run.config_name === column.config_name);
    if (column.run_id && !runs.some((run) => run.id === column.run_id)) column.run_id = null;
    return `<div class="method-column" data-column="${index}"><header>方法 ${index + 1}<button data-remove-column aria-label="移除方法" ${state.columns.length === 1 ? "disabled" : ""}>×</button></header>
      <select data-method-field="pipeline" aria-label="Pipeline">${options}</select>
      <select data-method-field="config_name" aria-label="配置"><option value="">全部配置</option>${configs}</select>
      <select data-method-field="run_id" aria-label="生成批次"><option value="">最新结果（按样本）</option>${runs.map((run) => `<option value="${escapeHtml(run.id)}" ${column.run_id === run.id ? "selected" : ""}>${escapeHtml(dateLabel(run.batch_started_at) + " · " + run.config_name + " · " + run.id)}</option>`).join("")}</select></div>`;
  }).join("");
  $("#addMethodBtn").disabled = !methods().length || state.columns.length >= 8;
  const layout = columnLayout();
  if (layout) {
    layout.columns = state.columns;
    layout.order = currentColumnOrder(layout);
    savePresentation();
  }
}

function thumbnailUrl(url) {
  return /^\/files\/(output|benchmarks)\/.+\.(png|jpe?g|webp|bmp|gif|tiff?)$/i.test(url)
    ? `/api/comparison/thumbnail?url=${encodeURIComponent(url)}`
    : url;
}

function previewImage(url, label, size) {
  return `<img src="${escapeHtml(thumbnailUrl(url))}" data-original-image="${escapeHtml(url)}" width="${size}" height="${size}" loading="lazy" decoding="async" alt="${escapeHtml(label)}" />`;
}

function imageButton(url, label, size, className = "") {
  return `<button type="button" class="${className}" data-full-image="${escapeHtml(url)}" title="${escapeHtml(label)}">${previewImage(url, label, size)}</button>`;
}

function imageButtons(urls) {
  return `<div class="reference-images">${urls.map((url, index) => imageButton(url, `参考图 ${index + 1}`, 54)).join("")}</div>`;
}

function inputColumn(urls) {
  const images = urls.length
    ? `<div class="input-column-images">${urls.map((url, index) => imageButton(url, `输入 / 参考图 ${index + 1}`, 384, "cell-image-button")).join("")}</div>`
    : '<div class="cell-missing">—</div>';
  return `<td class="input-column" data-order-key="inputs">${images}</td>`;
}

function copySelector(axis, value, label) {
  const sort = axis === "row" ? "行" : "列";
  return `<button class="compare-copy-selector" type="button" data-copy-axis="${axis}" data-copy-value="${escapeHtml(value)}" aria-pressed="false" aria-label="选择${sort} ${escapeHtml(label)}" title="选择此${sort}，Ctrl 多选"></button>`;
}

function syncCopySelection() {
  const buttons = [...matrix.querySelectorAll("[data-copy-axis]")];
  if (copySelection) {
    const { axis, values } = copySelection;
    const visible = new Set(buttons.filter(button => button.dataset.copyAxis === axis).map(button => button.dataset.copyValue));
    const retained = new Set([...values].filter(value => visible.has(value)));
    copySelection = retained.size ? { axis, values: retained } : null;
  }
  for (const button of buttons) {
    const selected = copySelection?.axis === button.dataset.copyAxis && copySelection.values.has(button.dataset.copyValue);
    button.setAttribute("aria-pressed", String(Boolean(selected)));
  }
  for (const row of matrix.querySelectorAll("tr[data-copy-row]")) {
    row.classList.toggle("copy-row-selected", copySelection?.axis === "row" && copySelection.values.has(row.dataset.copyRow));
  }
  for (const cell of matrix.querySelectorAll("[data-order-key], [data-copy-column]")) {
    const key = cell.dataset.orderKey || cell.dataset.copyColumn;
    cell.classList.toggle("copy-column-selected", copySelection?.axis === "column" && copySelection.values.has(key));
  }
  $("#copySelectionCanvasBtn").disabled = copyingCanvas || !copySelection;
}

function headingContent(key, defaultTitle, orderKey) {
  const title = presentation.titles[key] || defaultTitle;
  const handle = orderKey ? `<button class="column-drag-handle" type="button" aria-label="移动列 ${escapeHtml(title)}" title="拖拽调整顺序，也可用左右方向键移动">⠿</button>` : "";
  return `${copySelector("column", orderKey || key, title)}${handle}<span class="column-title">${escapeHtml(title)}</span><button class="edit-column-title" type="button" aria-label="编辑列名 ${escapeHtml(title)}">编辑</button>`;
}

function columnHeading(key, defaultTitle, orderKey) {
  return `<th scope="col" data-copy-column="${escapeHtml(orderKey || key)}"${orderKey ? ` data-order-key="${escapeHtml(orderKey)}"` : ""}><div class="column-heading" data-heading-key="${escapeHtml(key)}" data-default-title="${escapeHtml(defaultTitle)}">${headingContent(key, defaultTitle, orderKey)}</div></th>`;
}

function startHeadingEdit(heading) {
  const { headingKey, defaultTitle } = heading.dataset;
  const title = presentation.titles[headingKey] || defaultTitle;
  heading.innerHTML = `<form class="column-title-form"><input maxlength="120" aria-label="列名" value="${escapeHtml(title)}" /><button type="submit">保存</button></form>`;
  const form = heading.querySelector("form");
  const input = form.querySelector("input");
  function closeEditor() {
    heading.innerHTML = headingContent(headingKey, defaultTitle, heading.parentElement.dataset.orderKey);
    heading.querySelector(".edit-column-title").focus({ preventScroll: true });
    syncCopySelection();
  }
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const value = input.value.trim();
    if (value) presentation.titles[headingKey] = value;
    else delete presentation.titles[headingKey];
    savePresentation();
    closeEditor();
  });
  form.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      event.preventDefault();
      closeEditor();
    }
  });
  input.focus({ preventScroll: true });
  input.select();
}

function samplePrompt(prompt) {
  if (!prompt) return "";
  const characters = Array.from(prompt);
  if (characters.length <= 120) return `<p class="sample-prompt">${escapeHtml(prompt)}</p>`;
  const excerpt = characters.slice(0, 120).join("").replace(/\s+/g, " ").trimEnd();
  return `<details class="sample-prompt prompt-details"><summary><span class="prompt-excerpt">${escapeHtml(excerpt)}…</span><span class="prompt-more">展开提示词</span><span class="prompt-less">收起提示词</span></summary><p>${escapeHtml(prompt)}</p></details>`;
}

function renderCell(rowIndex, columnIndex, version = 0, imageIndex = 0) {
  const records = state.rows[rowIndex].cells[columnIndex];
  if (!records.length) return '<div class="cell-missing">—</div>';
  const record = records[version];
  const url = record.image_urls[imageIndex];
  const media = record.video_urls?.length
    ? `<video class="comparison-video" controls playsinline preload="none" poster="${escapeHtml(thumbnailUrl(url))}" src="${escapeHtml(record.video_urls[0])}"></video><a href="${escapeHtml(record.video_urls[0])}" download>下载视频</a>`
    : imageButton(url, label(record.pipeline) + " · " + record.label, 384, "cell-image-button");
  return `${media}
    <div class="cell-controls">
      ${records.length > 1 ? `<select data-cell-version aria-label="历史结果">${records.map((item, index) => `<option value="${index}" ${index === version ? "selected" : ""}>${escapeHtml(dateLabel(item.batch_started_at) + " · " + item.config_name + " · " + item.run_id)}</option>`).join("")}</select>` : ""}
      ${record.image_urls.length > 1 ? `<select data-cell-image data-version="${version}" aria-label="生成图像">${record.image_urls.map((_, index) => `<option value="${index}" ${index === imageIndex ? "selected" : ""}>图 ${index + 1} / ${record.image_urls.length}</option>`).join("")}</select>` : ""}
    </div>
    <details class="cell-details" data-detail-version="${version}"><summary>详情</summary></details>`;
}

function renderMatrix() {
  finishColumnDrag();
  if (!state.rows.length) {
    matrix.innerHTML = '<div class="compare-empty">暂无匹配的生成结果</div>';
    syncCopySelection();
    return;
  }
  const split = presentation.sampleLayout === "split";
  const showGt = presentation.showGt && state.rows.some((row) => row.gt_url);
  const methodCount = state.columns.length + Number(split) + Number(showGt);
  const occurrences = new Map();
  const methodHeaders = state.columns.map(({ id, pipeline, config_name, run_id }) => {
    const selection = JSON.stringify([currentSource()?.id, pipeline, config_name, run_id]);
    const occurrence = occurrences.get(selection) || 0;
    occurrences.set(selection, occurrence + 1);
    return columnHeading(`method:${selection}:${occurrence}`, label(pipeline), `model:${id}`);
  }).join("");
  matrix.innerHTML = `<table class="comparison-table" data-source="${escapeHtml(currentSource()?.id)}" style="--method-count: ${methodCount}"><colgroup><col class="sample-table-col" />${'<col class="method-table-col" />'.repeat(methodCount)}</colgroup><thead><tr>
    ${split ? columnHeading("text", "样本文本") + columnHeading("inputs", "输入 / 参考图", "inputs") : columnHeading("sample", "样本")}
    ${showGt ? columnHeading("gt", "GT 参考图", "gt") : ""}${methodHeaders}</tr></thead><tbody>${state.rows.map((row, rowIndex) => `<tr data-copy-row="${escapeHtml(row.case_id)}">
    <td class="sample-column" data-copy-column="${split ? "text" : "sample"}"><div class="sample-label-line">${copySelector("row", row.case_id, row.label)}<strong>${escapeHtml(row.label)}</strong></div><div class="row-tags"><span>${escapeHtml(row.task_type === "LightGuidedRelighting" ? "光源引导的重打光" : row.task_type === "LightGuidedVideoRelighting" ? "光源引导的视频重打光" : row.task_type)}</span>${currentSource()?.subsets?.length ? `<span>${escapeHtml(row.source_label)}</span>` : ""}${row.match_kind === "unresolved" ? '<span class="warning-tag">待分组</span>' : ""}${row.match_kind === "manual" ? '<span>手动分组</span>' : ""}${row.different_inputs ? '<span class="warning-tag" title="这些结果的输入内容不同，可展开各单元格详情核对">输入不同</span>' : ""}</div>${samplePrompt(row.prompt)}${split ? "" : imageButtons(row.reference_urls)}</td>
    ${split ? inputColumn(row.reference_urls) : ""}
    ${showGt ? `<td class="gt-column" data-order-key="gt">${row.gt_url ? imageButton(row.gt_url, "GT 参考图", 384, "cell-image-button") : '<div class="cell-missing">—</div>'}</td>` : ""}
    ${state.columns.map((column, columnIndex) => `<td data-order-key="model:${column.id}" data-row="${rowIndex}" data-cell-column="${columnIndex}">${renderCell(rowIndex, columnIndex)}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
  const layout = columnLayout();
  if (layout) applyColumnOrder(matrix.querySelector("table"), currentColumnOrder(layout));
  syncCopySelection();
}

async function loadView() {
  const requestId = ++state.requestId;
  copySelection = null;
  syncCopySelection();
  $("#compareError").classList.add("hidden");
  $("#exportBoardBtn").disabled = $("#importCanvasBtn").disabled = true;
  try {
    const source = currentSource();
    let data = { rows: [], total: 0, page: 1 };
    if (source && state.columns.length && !(state.selected instanceof Set && state.selected.size === 0)) {
      data = await api("/api/comparison/view", comparisonQuery(state.page, Number($("#pageSizeSelect").value)));
    }
    if (requestId !== state.requestId) return;
    state.rows = data.rows; state.total = data.total; state.page = data.page;
    renderMatrix();
    const pages = Math.max(1, Math.ceil(state.total / Number($("#pageSizeSelect").value)));
    $("#rowCount").textContent = `${state.total} 个样本`;
    $("#pageLabel").textContent = `${state.page} / ${pages}`;
    $("#prevPageBtn").disabled = state.page <= 1;
    $("#nextPageBtn").disabled = state.page >= pages;
    $("#exportBoardBtn").disabled = !state.rows.length;
    $("#importCanvasBtn").disabled = importingCanvas || !state.rows.length;
  } catch (error) {
    if (requestId === state.requestId) showError(error);
  }
}

function comparisonQuery(page, pageSize) {
  return {
    source: currentSource().id,
    columns: state.columns.map(({ pipeline, config_name, run_id }) => ({ pipeline, config_name, run_id })),
    ...subsetFilters(), sample_ids: state.selected === null ? [] : [...state.selected],
    query: $("#queryInput").value, only_common: presentation.onlyCommon, page, page_size: pageSize,
  };
}

async function comparisonCanvas(includeLabels, selection = null) {
  if (!state.rows.length) throw new Error("暂无可用的对比结果");
  const source = currentSource(), query = comparisonQuery(1, 50);
  const modelKeys = new Map(state.columns.map(({ id }, index) => [`model:${id}`, index]));
  const order = currentColumnOrder(columnLayout());
  const splitInputs = presentation.sampleLayout === "split", showGt = presentation.showGt;
  const headings = new Map(Array.from(matrix.querySelectorAll("th[data-order-key]"), header =>
    [header.dataset.orderKey, header.querySelector(".column-title")?.textContent || header.querySelector("input")?.value]));
  const versions = new Map();
  for (const cell of matrix.querySelectorAll("td[data-cell-column]")) {
    const row = state.rows[Number(cell.dataset.row)];
    versions.set(`${row.case_id}/${cell.dataset.cellColumn}`, [
      Number(cell.querySelector("[data-cell-version]")?.value || 0),
      Number(cell.querySelector("[data-cell-image]")?.value || 0),
    ]);
  }
  let rows = state.rows;
  if (selection?.axis === "row") {
    rows = rows.filter(row => selection.values.has(row.case_id));
  } else if ($("#compareExportScope").value === "all" && state.total > rows.length) {
    const displayed = new Map(rows.map(row => [row.case_id, row]));
    rows = [];
    for (let page = 1; ; page++) {
      const data = await api("/api/comparison/view", { ...query, page });
      rows.push(...data.rows.map(row => displayed.get(row.case_id) || row));
      if (page * query.page_size >= data.total || !data.rows.length) break;
    }
  }
  const inputCount = rows.reduce((count, row) => Math.max(count, row.reference_urls.length), 0);
  const gtAvailable = showGt && rows.some(row => row.gt_url);
  let keys = splitInputs ? order : ["inputs", ...order.filter(key => key !== "inputs")];
  if (selection?.axis === "column") {
    keys = splitInputs ? ["text", ...keys] : ["sample", ...keys.filter(key => key !== "inputs")];
    keys = keys.filter(key => selection.values.has(key));
  }
  function imageCell(url, caption, provenance = {}) {
    return url ? { kind: "image", url, caption: includeLabels ? caption : "", provenance } : { kind: "empty" };
  }
  return {
    title: `${source.label} · 结果对比`.slice(0, 120),
    rows: rows.map(row => ({
      label: includeLabels ? row.label.slice(0, 200) : "",
      cells: keys.flatMap(key => {
        if (key === "text") return [{ kind: "text", text: String(row.prompt || row.label).slice(0, 10000) }];
        if (key === "inputs" || key === "sample") {
          const inputs = Array.from({ length: inputCount }, (_, index) => imageCell(
            row.reference_urls[index], headings.get(key) || "原图 / 参考图", { role: "input", source: row.source, sample_id: row.label },
          ));
          return key === "sample" ? [{ kind: "text", text: String(row.prompt || row.label).slice(0, 10000) }, ...inputs] : inputs;
        }
        if (key === "gt") {
          return gtAvailable ? [imageCell(row.gt_url, headings.get(key) || "GT", { role: "gt", source: row.source, sample_id: row.label })] : [];
        }
        const index = modelKeys.get(key);
        const [version, imageIndex] = versions.get(`${row.case_id}/${index}`) || [0, 0];
        const record = row.cells[index]?.[version];
        return [record ? imageCell(record.image_urls[imageIndex], headings.get(key) || label(record.pipeline), {
          role: "output", pipeline: record.pipeline, config_name: record.config_name,
          run_id: record.run_id, sample_id: record.sample_id, source: record.source, prompt: record.prompt,
        }) : { kind: "empty" }];
      }),
    })),
  };
}

async function copySelectionToCanvas() {
  if (!copySelection || copyingCanvas) return;
  const selection = copySelection;
  const status = $("#compareCopyStatus");
  copyingCanvas = true;
  status.textContent = "正在复制…";
  syncCopySelection();
  try {
    const layout = await comparisonCanvas(false, selection);
    if (!layout.rows.length || !layout.rows.some(row => row.cells.length)) throw new Error("所选行列没有可复制的内容");
    copyCanvasTable(selection.axis, layout.rows);
    status.textContent = `已复制 ${selection.values.size} ${selection.axis === "row" ? "行" : "列"}，在 Canvas 按 Ctrl+V`;
  } catch (error) {
    status.textContent = "";
    showError(error);
  } finally {
    copyingCanvas = false;
    syncCopySelection();
  }
}

$("#importCanvasBtn").onclick = async () => {
  importingCanvas = true;
  $("#importCanvasBtn").disabled = true;
  $("#compareError").classList.add("hidden");
  try {
    const layout = await comparisonCanvas(false);
    if (layout.rows.length > 60 || layout.rows.some(row => row.cells.length > 40)
      || layout.rows.reduce((count, row) => count + row.cells.length, 0) > 600) {
      throw new Error("所选结果超过单张 Canvas 的容量，请选较少样本或改为当前页");
    }
    const board = await api("/api/canvas/boards", layout);
    window.location.assign(`/canvas#${encodeURIComponent(board.id)}`);
  } catch (error) {
    showError(error);
  } finally {
    importingCanvas = false;
    $("#importCanvasBtn").disabled = !state.rows.length;
  }
};

function selectSource() {
  state.selected = null; state.page = 1;
  presentation.source = currentSource()?.id || "";
  renderSubsetFilters();
  const methodNames = new Set(methods().map((method) => method.pipeline));
  const saved = columnLayout()?.columns || [];
  state.columns = saved.filter((column) => methodNames.has(column.pipeline)).slice(0, 8);
  columnSequence = Math.max(columnSequence, ...state.columns.map((column) => column.id));
  if (!state.columns.length) {
    state.columns = methods().slice(0, currentSource()?.subsets?.length ? 8 : 2).map((method) => ({ id: ++columnSequence, pipeline: method.pipeline, config_name: null, run_id: null }));
  }
  $("#groupsBtn").disabled = state.sourceId !== "users";
  $("#samplesBtn").disabled = !currentSource();
  renderColumns();
  return loadView();
}

async function refresh(keep = true) {
  const previous = state.sourceId || presentation.source;
  state.catalog = await api("/api/comparison/catalog");
  const restored = state.catalog.sources.some((source) => source.id === previous);
  state.sourceId = restored ? previous : state.catalog.sources[0]?.id || "";
  renderSources(state.catalog.sources, state.sourceId);
  if (restored) {
    if (keep) {
      const valid = new Set(methods().map((method) => method.pipeline));
      state.columns = state.columns.filter((column) => valid.has(column.pipeline));
      if (state.columns.length) { renderSubsetFilters(true); renderColumns(); await loadView(); return; }
    }
  }
  await selectSource();
}

function renderSampleChoices() {
  const query = $("#sampleFilter").value.toLowerCase();
  $("#sampleChoices").innerHTML = state.samples.filter((sample) => `${sample.label} ${sample.prompt}`.toLowerCase().includes(query)).map((sample) => `<label class="compare-choice"><input type="checkbox" data-sample-key="${escapeHtml(sample.case_id)}" ${state.sampleDraft.has(sample.case_id) ? "checked" : ""} /><span><strong>${escapeHtml(sample.label)}</strong>${currentSource()?.subsets?.length ? `<p>${escapeHtml(sample.source_label)}</p>` : ""}<p>${escapeHtml(sample.prompt)}</p></span></label>`).join("");
  $("#sampleSelectionCount").textContent = `${state.sampleDraft.size} / ${state.samples.length}`;
}

async function openSamples() {
  try {
    const data = await api(`/api/comparison/samples?${new URLSearchParams({ source: currentSource().id, ...subsetFilters() })}`);
    state.samples = data.samples;
    state.sampleDraft = new Set(state.selected === null ? state.samples.map((sample) => sample.case_id) : state.selected);
    $("#sampleFilter").value = ""; renderSampleChoices(); $("#samplesDialog").showModal();
  } catch (error) { showError(error); }
}

function renderGroupChoices() {
  const query = $("#groupFilter").value.toLowerCase();
  $("#groupChoices").innerHTML = state.groupRecords.filter((record) => `${record.pipeline} ${record.prompt} ${record.label}`.toLowerCase().includes(query)).map((record) => `<label class="compare-choice"><input type="checkbox" data-result-key="${escapeHtml(record.result_id)}" ${state.groupDraft.has(record.result_id) ? "checked" : ""} />${previewImage(record.image_urls[0], "结果缩略图", 55)}<span><strong>${escapeHtml(label(record.pipeline))} · ${escapeHtml(record.label)}</strong><p>${escapeHtml(record.prompt)}</p><p>${escapeHtml(dateLabel(record.batch_started_at))} · ${escapeHtml(record.config_name)}</p></span></label>`).join("");
}

async function saveGroup(reset) {
  $("#groupError").textContent = "";
  try {
    await api("/api/comparison/group", { result_ids: [...state.groupDraft], name: reset ? null : $("#groupNameInput").value });
    $("#groupsDialog").close(); state.selected = null; state.page = 1; await refresh();
  } catch (error) { $("#groupError").textContent = error.message; }
}

const renderSources = mountComparisonSources($("#comparisonSourcePicker"), (id) => {
  if (id === state.sourceId) return;
  state.sourceId = id;
  renderSources(state.catalog.sources, id);
  selectSource();
}, escapeHtml);
$("#subsetGroupSelect").addEventListener("change", () => {
  $("#subsetSelect").value = ""; renderSubsetFilters(true);
  state.selected = null; state.page = 1; loadView();
});
$("#subsetSelect").addEventListener("change", () => { state.selected = null; state.page = 1; loadView(); });
$("#addMethodBtn").addEventListener("click", () => {
  if (state.columns.length >= 8 || !methods().length) return;
  const unused = methods().find((method) => !state.columns.some((column) => column.pipeline === method.pipeline)) || methods()[0];
  state.columns.push({ id: ++columnSequence, pipeline: unused.pipeline, config_name: null, run_id: null });
  renderColumns(); loadView();
});
$("#methodColumns").addEventListener("change", (event) => {
  const name = event.target.dataset.methodField;
  if (!name) return;
  const column = state.columns[Number(event.target.closest("[data-column]").dataset.column)];
  column[name] = event.target.value || null;
  if (name === "pipeline") { column.config_name = null; column.run_id = null; }
  if (name === "config_name") column.run_id = null;
  state.page = 1; renderColumns(); loadView();
});
$("#methodColumns").addEventListener("click", (event) => {
  if (!event.target.closest("[data-remove-column]") || state.columns.length <= 1) return;
  state.columns.splice(Number(event.target.closest("[data-column]").dataset.column), 1);
  renderColumns(); loadView();
});
$("#matrixViewport").addEventListener("change", (event) => {
  const cell = event.target.closest("[data-row]");
  if (!cell) return;
  const version = event.target.hasAttribute("data-cell-version") ? Number(event.target.value) : Number(event.target.dataset.version);
  const index = event.target.hasAttribute("data-cell-image") ? Number(event.target.value) : 0;
  cell.innerHTML = renderCell(Number(cell.dataset.row), Number(cell.dataset.cellColumn), version, index);
});
$("#matrixViewport").addEventListener("click", (event) => {
  const selector = event.target.closest("[data-copy-axis]");
  if (selector) {
    copySelection = toggleSelection(copySelection, selector.dataset.copyAxis, selector.dataset.copyValue,
      event.ctrlKey || event.metaKey);
    syncCopySelection();
    return;
  }
  const edit = event.target.closest(".edit-column-title");
  if (edit) startHeadingEdit(edit.closest("[data-heading-key]"));
});
$("#copySelectionCanvasBtn").onclick = copySelectionToCanvas;
document.addEventListener("keydown", event => {
  if (!copySelection || !(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "c"
    || event.target.closest("input,textarea,select,[contenteditable]") || document.querySelector("dialog[open]")) return;
  event.preventDefault();
  copySelectionToCanvas();
});
matrix.addEventListener("pointerdown", (event) => {
  const handle = event.target.closest(".column-drag-handle");
  if (!handle || event.button !== 0 || columnDrag) return;
  event.preventDefault();
  const header = handle.closest("th");
  handle.focus({ preventScroll: true });
  handle.setPointerCapture(event.pointerId);
  columnDrag = {
    table: header.closest("table"), header, handle, pointerId: event.pointerId,
    x: event.clientX, y: event.clientY, target: null, frame: null,
  };
  header.classList.add("column-dragging");
  matrix.classList.add("is-dragging-column");
});
matrix.addEventListener("pointermove", (event) => {
  if (columnDrag?.pointerId !== event.pointerId) return;
  columnDrag.x = event.clientX;
  columnDrag.y = event.clientY;
  if (columnDrag.frame === null) columnDrag.frame = requestAnimationFrame(columnDragFrame);
});
matrix.addEventListener("pointerup", (event) => {
  const drag = columnDrag;
  if (drag?.pointerId !== event.pointerId) return;
  drag.x = event.clientX;
  drag.y = event.clientY;
  updateColumnDragTarget();
  const target = drag.target;
  finishColumnDrag();
  if (target) {
    moveColumn(drag.table, drag.header.dataset.orderKey, target.dataset.orderKey);
    drag.handle.focus({ preventScroll: true });
  }
});
for (const type of ["pointercancel", "lostpointercapture"]) {
  matrix.addEventListener(type, (event) => {
    if (columnDrag?.pointerId === event.pointerId) finishColumnDrag();
  });
}
matrix.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && columnDrag) finishColumnDrag();
  const handle = event.target.closest(".column-drag-handle");
  if (!handle || !["ArrowLeft", "ArrowRight"].includes(event.key)) return;
  event.preventDefault();
  const header = handle.closest("th");
  const target = event.key === "ArrowLeft" ? header.previousElementSibling : header.nextElementSibling;
  if (!target?.dataset.orderKey) return;
  moveColumn(header.closest("table"), header.dataset.orderKey, target.dataset.orderKey);
  handle.focus({ preventScroll: true });
  header.scrollIntoView({ block: "nearest", inline: "nearest" });
});
$("#matrixViewport").addEventListener("toggle", (event) => {
  const details = event.target;
  if (!details.matches(".cell-details[open]") || details.childElementCount > 1) return;
  const cell = details.closest("[data-row]");
  if (!cell) return;
  const record = state.rows[Number(cell.dataset.row)].cells[Number(cell.dataset.cellColumn)][Number(details.dataset.detailVersion)];
  details.insertAdjacentHTML("beforeend", `<p>${escapeHtml(dateLabel(record.batch_started_at))}<br />${escapeHtml(record.config_name)} · seed ${escapeHtml(record.seed ?? "随机")} · ${escapeHtml(record.width)}×${escapeHtml(record.height)} · ${escapeHtml(record.num_inference_steps)} steps<br />生成耗时 ${escapeHtml(durationLabel(record.generation_duration_seconds))}</p><p>${escapeHtml(record.prompt)}</p>${record.negative_prompt ? `<p>Negative: ${escapeHtml(record.negative_prompt)}</p>` : ""}${imageButtons(record.reference_urls)}${(record.reference_video_urls || []).map(url => `<video class="comparison-video" controls playsinline preload="none" src="${escapeHtml(url)}"></video>`).join("")}`);
}, true);
document.addEventListener("click", (event) => {
  const target = event.target.closest("[data-full-image]");
  if (!target) return;
  $("#largeImage").src = target.dataset.fullImage; $("#imageDialog").showModal();
});
document.addEventListener("error", (event) => {
  const image = event.target;
  if (image instanceof HTMLImageElement && image.dataset.originalImage && image.getAttribute("src") !== image.dataset.originalImage) {
    image.src = image.dataset.originalImage;
  }
}, true);
$("#closeImageBtn").addEventListener("click", () => $("#imageDialog").close());
$("#refreshBtn").addEventListener("click", () => refresh().catch(showError));
$("#samplesBtn").addEventListener("click", openSamples);
$("#sampleFilter").addEventListener("input", renderSampleChoices);
$("#sampleChoices").addEventListener("change", (event) => {
  const key = event.target.dataset.sampleKey;
  if (!key) return;
  event.target.checked ? state.sampleDraft.add(key) : state.sampleDraft.delete(key);
  $("#sampleSelectionCount").textContent = `${state.sampleDraft.size} / ${state.samples.length}`;
});
$("#allSamplesBtn").addEventListener("click", () => { state.sampleDraft = new Set(state.samples.map((sample) => sample.case_id)); renderSampleChoices(); });
$("#noSamplesBtn").addEventListener("click", () => { state.sampleDraft.clear(); renderSampleChoices(); });
$("#applySamplesBtn").addEventListener("click", () => { state.selected = new Set(state.sampleDraft); state.page = 1; $("#samplesDialog").close(); loadView(); });
$("#groupsBtn").addEventListener("click", async () => {
  try {
    state.groupRecords = (await api("/api/comparison/records?source=users")).records;
    state.groupDraft.clear(); $("#groupNameInput").value = ""; $("#groupFilter").value = ""; $("#groupError").textContent = "";
    renderGroupChoices(); $("#groupsDialog").showModal();
  } catch (error) { showError(error); }
});
$("#groupFilter").addEventListener("input", renderGroupChoices);
$("#groupChoices").addEventListener("change", (event) => {
  const key = event.target.dataset.resultKey;
  if (key) event.target.checked ? state.groupDraft.add(key) : state.groupDraft.delete(key);
});
$("#applyGroupsBtn").addEventListener("click", () => saveGroup(false));
$("#resetGroupsBtn").addEventListener("click", () => saveGroup(true));
let searchTimer;
$("#queryInput").addEventListener("input", () => { clearTimeout(searchTimer); searchTimer = setTimeout(() => { state.page = 1; loadView(); }, 200); });
$("#onlyCommonInput").checked = presentation.onlyCommon;
$("#sampleLayoutSelect").value = presentation.sampleLayout;
$("#showGtInput").checked = presentation.showGt;
$("#onlyCommonInput").addEventListener("change", (event) => {
  presentation.onlyCommon = event.target.checked;
  savePresentation();
  state.page = 1;
  loadView();
});
$("#sampleLayoutSelect").addEventListener("change", (event) => {
  presentation.sampleLayout = event.target.value;
  savePresentation();
  renderMatrix();
});
$("#showGtInput").addEventListener("change", (event) => {
  presentation.showGt = event.target.checked;
  savePresentation();
  renderMatrix();
});
$("#pageSizeSelect").addEventListener("change", () => { state.page = 1; loadView(); });
$("#prevPageBtn").addEventListener("click", () => { if (state.page > 1) { state.page -= 1; loadView(); } });
$("#nextPageBtn").addEventListener("click", () => { state.page += 1; loadView(); });
mountAuxiliaryWindow();
mountEvaluationDialog({
  context: () => ({ source: currentSource(), subset: subsetFilters().subset }),
  api,
  label,
  escapeHtml,
});
mountBoardExport(() => comparisonCanvas(true));
try { await refresh(false); } catch (error) { showError(error); $("#matrixViewport").innerHTML = '<div class="compare-empty">加载失败，请刷新</div>'; }
