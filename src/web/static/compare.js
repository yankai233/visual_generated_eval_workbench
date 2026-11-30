import { mountAuxiliaryWindow } from "./auxiliary-window.js?v=4";
import { mountBoardExport } from "./canvas-board-export.js?v=21";
import { copyCanvasTable } from "./canvas-board-transfer.js?v=2";
import { toggleSelection } from "./canvas-board-groups.js?v=2";
import { mountEvaluationDialog } from "./comparison-evaluation.js?v=3";
import { mountComparisonSources, relightBenchmarks, relightComparisonSource } from "./comparison-sources.js?v=13";
import { comparisonSampleText, localizedLightingCaseIds } from "./comparison-lighting-text.js?v=1";
import { cachedChinese, promptMarkup, resultPrompts, translatePrompts } from "./display-prompt.js?v=1";

const $ = (selector) => document.querySelector(selector);
const matrix = $("#matrixViewport");
const matrixScroll = $("#matrixScrollControls");
const methodColumns = $("#methodColumns");
const maximumColumns = 16;
const escapeHtml = (value) => String(value ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#039;");
const editingModes = {
  direct_prompt: { label: "直接提示编辑", promptFile: "gen_prompt.json" },
  vlm_planned: { label: "VLM 规划式编辑", promptFile: "vlm_prompt.json" },
};
const state = { catalog: { sources: [], pipeline_labels: {} }, sourceId: "", columns: [], rows: [], page: 1, total: 0, selected: null, samples: [], sampleDraft: new Set(), groupRecords: [], groupDraft: new Set(), requestId: 0 };
const presentationKey = "workbench.compare.presentation.v1";
const presentation = { sampleLayout: "combined", showGt: true, onlyCommon: false, titles: {}, layouts: {}, source: "", relightBenchmark: "", relightFilters: {} };
try {
  const saved = JSON.parse(localStorage.getItem(presentationKey)) || {};
  if (saved.sampleLayout === "split") presentation.sampleLayout = "split";
  if (typeof saved.showGt === "boolean") presentation.showGt = saved.showGt;
  if (typeof saved.onlyCommon === "boolean") presentation.onlyCommon = saved.onlyCommon;
  if (saved.titles && typeof saved.titles === "object") presentation.titles = saved.titles;
  if (saved.layouts && typeof saved.layouts === "object") presentation.layouts = saved.layouts;
  if (typeof saved.source === "string") presentation.source = saved.source;
  if (typeof saved.relightBenchmark === "string") presentation.relightBenchmark = saved.relightBenchmark;
  if (saved.relightFilters && typeof saved.relightFilters === "object") presentation.relightFilters = saved.relightFilters;
} catch {}
let columnSequence = 0;
let columnDrag = null;
let importingCanvas = false;
let copySelection = null, copyingCanvas = false;

function measureMatrixScroll() {
  const width = matrix.clientWidth, contentWidth = matrix.scrollWidth;
  matrixScroll.hidden = width >= contentWidth;
  if (matrixScroll.hidden) return;
  matrixScroll.max = contentWidth - width;
  matrixScroll.value = matrix.scrollLeft;
  matrixScroll.style.width = `${width}px`;
  matrixScroll.style.setProperty("--scroll-thumb-width", `${Math.max(22, Math.round(width * width / contentWidth))}px`);
}

matrixScroll.addEventListener("input", () => { matrix.scrollLeft = matrixScroll.valueAsNumber; });
matrix.addEventListener("scroll", () => { matrixScroll.value = matrix.scrollLeft; }, { passive: true });
new ResizeObserver(measureMatrixScroll).observe(matrix);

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
  if (!source) return null;
  const { prompt_version, editing_mode } = relightFilters();
  const key = prompt_version || editing_mode ? JSON.stringify([source, prompt_version, editing_mode]) : source;
  return presentation.layouts[key] ??= { columns: [], order: [] };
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

function moveColumn(surface, sourceKey, targetKey) {
  const layout = columnLayout();
  const table = matrix.querySelector("table");
  const currentTable = table?.dataset.source === currentSource()?.id ? table : null;
  const methodsOnly = surface === methodColumns;
  if (!layout || (!methodsOnly && !currentTable) || sourceKey === targetKey) return false;
  const current = currentColumnOrder(layout);
  const isMethod = key => key.startsWith("model:");
  const order = methodsOnly ? current.filter(isMethod) : current;
  const from = order.indexOf(sourceKey);
  const to = order.indexOf(targetKey);
  if (from < 0 || to < 0) return false;
  order.splice(from, 1);
  order.splice(to, 0, sourceKey);
  let index = 0;
  layout.order = methodsOnly ? current.map(key => isMethod(key) ? order[index++] : key) : order;
  if (currentTable) applyColumnOrder(currentTable, layout.order);
  renderColumns();
  return true;
}

function updateColumnDragTarget() {
  const drag = columnDrag;
  const cell = document.elementFromPoint(drag.x, drag.y)?.closest("[data-order-key]");
  const target = drag.surface === matrix
    ? (cell?.closest("table") === drag.header.closest("table")
      ? Array.from(drag.header.parentElement.cells).find(header => header.dataset.orderKey === cell.dataset.orderKey) : null)
    : (cell?.parentElement === methodColumns ? cell : null);
  drag.target?.classList.remove("column-drop-before", "column-drop-after");
  drag.target = target !== drag.header ? target : null;
  if (drag.target) {
    const following = drag.header.compareDocumentPosition(drag.target) & Node.DOCUMENT_POSITION_FOLLOWING;
    drag.target.classList.add(following ? "column-drop-after" : "column-drop-before");
  }
}

function columnDragFrame() {
  const drag = columnDrag;
  drag.frame = null;
  const { surface } = drag;
  const { left, right, top, bottom } = surface.getBoundingClientRect();
  const previous = surface.scrollLeft;
  if (drag.x >= left && drag.x <= right && drag.y >= top && drag.y <= bottom) {
    if (drag.x < left + 42) surface.scrollLeft -= 16;
    else if (drag.x > right - 42) surface.scrollLeft += 16;
  }
  updateColumnDragTarget();
  if (surface.scrollLeft !== previous) drag.frame = requestAnimationFrame(columnDragFrame);
}

function finishColumnDrag() {
  const drag = columnDrag;
  if (!drag) return;
  columnDrag = null;
  if (drag.frame !== null) cancelAnimationFrame(drag.frame);
  drag.target?.classList.remove("column-drop-before", "column-drop-after");
  drag.header.classList.remove("column-dragging");
  drag.surface.classList.remove("is-dragging-column");
  if (drag.handle.hasPointerCapture(drag.pointerId)) drag.handle.releasePointerCapture(drag.pointerId);
}

matrix.addEventListener("wheel", event => {
  if (!event.shiftKey || event.ctrlKey || event.deltaX || !event.deltaY || matrix.scrollWidth <= matrix.clientWidth) return;
  event.preventDefault();
  const unit = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? matrix.clientWidth : 1;
  matrix.scrollLeft += event.deltaY * unit;
}, { passive: false });

function label(pipeline) {
  return state.catalog.pipeline_labels[pipeline] || pipeline;
}

function configLabel(config) {
  const reviewConfig = /^commercial_v(\d+)_(?:agent|vlm)_(once|review)$/.exec(config);
  if (reviewConfig) return `V${reviewConfig[1]} ${reviewConfig[2] === "once" ? "不检查" : "检查"}`;
  const archivedLabel = /^(V\d+(?: VLM)?) (首图|复查)$/.exec(config);
  if (archivedLabel) return `${archivedLabel[1]} ${archivedLabel[2] === "首图" ? "不检查" : "检查"}`;
  return ({
    commercial_v2: "V2",
    commercial_v4: "V4",
    commercial_v7: "V7",
    commercial_v7_e2e: "V7",
    commercial_v8_e2e: "V8",
  })[config] || config;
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
  const available = currentSource()?.methods || [];
  const { prompt_version, editing_mode } = relightFilters();
  if (!prompt_version && !editing_mode) return available;
  return available.flatMap(method => {
    const runs = method.runs.filter(run => (!prompt_version || run.prompt_version === prompt_version)
      && (!editing_mode || run.editing_mode === editing_mode));
    return runs.length ? [{ ...method, runs, configs: [...new Set(runs.map(run => run.config_name))].sort() }] : [];
  });
}

function relightSources() {
  return [...relightBenchmarks.keys()].flatMap(id => state.catalog.sources.filter(source => source.id === id));
}

function relightFilters() {
  return relightBenchmarks.has(state.sourceId) ? presentation.relightFilters[state.sourceId] || {} : {};
}

function renderRelightControls() {
  const active = relightBenchmarks.has(state.sourceId);
  for (const id of ["relightBenchmarkField", "relightVersionField", "relightModeField"]) $("#" + id).classList.toggle("hidden", !active);
  if (!active) return;
  presentation.relightBenchmark = state.sourceId;
  const benchmark = $("#relightBenchmarkSelect");
  benchmark.replaceChildren(...relightSources().map(source =>
    new Option(`${relightBenchmarks.get(source.id)} · ${source.sample_count}`, source.id)));
  benchmark.value = state.sourceId;

  const runs = currentSource().methods.flatMap(method => method.runs);
  const filters = relightFilters();
  const versions = [...new Set(runs.map(run => run.prompt_version).filter(Boolean))].sort((a, b) => b - a);
  const version = versions.includes(filters.prompt_version) ? filters.prompt_version : null;
  const mode = Object.keys(editingModes).filter(key =>
    runs.some(run => (!version || run.prompt_version === version) && run.editing_mode === key));
  const selectedMode = mode.includes(filters.editing_mode) ? filters.editing_mode : null;
  presentation.relightFilters[state.sourceId] = {
    ...(version ? { prompt_version: version } : {}),
    ...(selectedMode ? { editing_mode: selectedMode } : {}),
  };
  const versionSelect = $("#relightVersionSelect"), modeSelect = $("#relightModeSelect");
  versionSelect.replaceChildren(new Option("全部版本", ""), ...versions.map(v => new Option(`V${v}`, v)));
  modeSelect.replaceChildren(new Option("全部编辑方式", ""), ...mode.map(key => new Option(editingModes[key].label, key)));
  versionSelect.value = version ?? "";
  modeSelect.value = selectedMode ?? "";
  versionSelect.disabled = !versions.length;
  modeSelect.disabled = !mode.length;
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
  if (columnDrag?.surface === methodColumns) finishColumnDrag();
  const layout = columnLayout();
  const byKey = new Map(state.columns.map((column, index) => [`model:${column.id}`, index]));
  const order = layout ? currentColumnOrder(layout) : [...byKey.keys()];
  const available = methods();
  methodColumns.innerHTML = order.filter(key => byKey.has(key)).map((key, position) => {
    const index = byKey.get(key);
    const column = state.columns[index];
    const method = available.find((item) => item.pipeline === column.pipeline);
    const allRuns = method?.runs || [];
    const availableModes = Object.keys(editingModes).filter(mode => allRuns.some(run => run.editing_mode === mode));
    if (column.editing_mode && !availableModes.includes(column.editing_mode)) column.editing_mode = null;
    const modeRuns = allRuns.filter(run => !column.editing_mode || run.editing_mode === column.editing_mode);
    const availableConfigs = (method?.configs || []).filter(config => !column.editing_mode || modeRuns.some(run => run.config_name === config));
    if (column.config_name && !availableConfigs.includes(column.config_name)) column.config_name = null;
    const options = available.map((item) => `<option value="${escapeHtml(item.pipeline)}" ${column.pipeline === item.pipeline ? "selected" : ""}>${escapeHtml(label(item.pipeline))}</option>`).join("");
    const configs = availableConfigs.map((config) => `<option value="${escapeHtml(config)}" ${column.config_name === config ? "selected" : ""}>${escapeHtml(configLabel(config))}</option>`).join("");
    const modeOptions = availableModes.map(mode => `<option value="${mode}" ${column.editing_mode === mode ? "selected" : ""}>${editingModes[mode].label}</option>`).join("");
    const runs = new Map();
    for (const run of modeRuns) {
      if ((!column.config_name || run.config_name === column.config_name) && !runs.has(run.id)) runs.set(run.id, run);
    }
    if (column.run_id && !runs.has(column.run_id)) column.run_id = null;
    return `<div class="method-column" data-column="${index}" data-order-key="${escapeHtml(key)}"><header><span class="method-position"><button type="button" class="column-drag-handle" aria-label="移动方法 ${position + 1}" title="拖拽调整顺序，也可用左右方向键移动">⠿</button><span>方法 ${position + 1}</span></span><button data-remove-column aria-label="移除方法" ${state.columns.length === 1 ? "disabled" : ""}>×</button></header>
      <select data-method-field="pipeline" aria-label="Pipeline">${options}</select>
      ${modeOptions ? `<select data-method-field="editing_mode" aria-label="编辑方式"><option value="">全部编辑方式</option>${modeOptions}</select>` : ""}
      <select data-method-field="config_name" aria-label="配置"><option value="">全部配置</option>${configs}</select>
      <select data-method-field="run_id" aria-label="生成批次"><option value="">最新结果（按样本）</option>${[...runs.values()].map((run) => `<option value="${escapeHtml(run.id)}" ${column.run_id === run.id ? "selected" : ""}>${escapeHtml(dateLabel(run.batch_started_at) + " · " + configLabel(run.config_name) + " · " + run.id)}</option>`).join("")}</select></div>`;
  }).join("");
  $("#addMethodBtn").disabled = !available.length || state.columns.length >= maximumColumns;
  if (layout) {
    layout.columns = state.columns;
    layout.order = order;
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
  const hint = axis === "column" ? "勾选或取消勾选此列" : "选择此行，Ctrl 多选";
  return `<button class="compare-copy-selector" type="button" data-copy-axis="${axis}" data-copy-value="${escapeHtml(value)}" aria-pressed="false" aria-label="选择${sort} ${escapeHtml(label)}" title="${hint}"></button>`;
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

const sampleChinese = (row, text) => row === text ? row.prompt_zh : text.prompt;

function resultDetailsMarkup(record, includeMedia = true) {
  const mode = editingModes[record.editing_mode];
  const modeInfo = mode ? `${mode.label} · ${mode.promptFile}<br />` : "";
  const review = record.agent_review;
  const reviewInfo = review ? `<p><strong>VLM 检查 · ${review.selected === "retry" ? "采用重试" : "保留首图"}</strong></p>`
    + promptMarkup(review.diagnosis, "", { label: "诊断" })
    + promptMarkup(review.observation, "", { label: "检查观察" })
    + promptMarkup(review.reason, "", { label: "选择理由" })
    + (Array.isArray(review.checks) ? review.checks.filter(check => typeof check === "string").map(check => promptMarkup(check, "", { label: "检查要点" })).join("") : "") : "";
  const media = includeMedia ? imageButtons(record.reference_urls) + (record.reference_video_urls || [])
    .map(url => `<video class="comparison-video" controls playsinline preload="none" src="${escapeHtml(url)}"></video>`).join("") : "";
  return `<p>${escapeHtml(dateLabel(record.batch_started_at))}<br />${modeInfo}${escapeHtml(configLabel(record.config_name))} · 随机种子 ${escapeHtml(record.seed ?? "随机")} · ${escapeHtml(record.width)}×${escapeHtml(record.height)} · ${escapeHtml(record.num_inference_steps)} 步<br />生成耗时 ${escapeHtml(durationLabel(record.generation_duration_seconds))}</p>${resultPrompts(record)}${reviewInfo}${media}`;
}

function renderResultCell(records, version = 0, imageIndex = 0, offline = false) {
  if (!records.length) return '<div class="cell-missing">—</div>';
  const record = records[version];
  const url = record.image_urls[imageIndex];
  const alt = label(record.pipeline) + " · " + comparisonSampleText(record).label;
  const mode = editingModes[record.editing_mode];
  const badge = mode ? `<span class="editing-mode-tag" data-editing-mode="${escapeHtml(record.editing_mode)}">${mode.label}</span>` : "";
  if (offline) {
    const image = url ? `<div class="cell-image-button">${previewImage(url, alt, 384)}</div>` : '<div class="cell-missing">—</div>';
    return `${image}${badge ? `<div class="cell-controls">${badge}</div>` : ""}<details class="cell-details"><summary>详情</summary>${resultDetailsMarkup(record, false)}</details>`;
  }
  const media = record.video_urls?.length
    ? `<video class="comparison-video" controls playsinline preload="none" poster="${escapeHtml(thumbnailUrl(url))}" src="${escapeHtml(record.video_urls[0])}"></video><a href="${escapeHtml(record.video_urls[0])}" download>下载视频</a>`
    : imageButton(url, alt, 384, "cell-image-button");
  return `${media}
    <div class="cell-controls">
      ${badge}
      ${records.length > 1 ? `<select data-cell-version aria-label="历史结果">${records.map((item, index) => `<option value="${index}" ${index === version ? "selected" : ""}>${escapeHtml(dateLabel(item.batch_started_at) + " · " + configLabel(item.config_name) + " · " + item.run_id)}</option>`).join("")}</select>` : ""}
      ${record.image_urls.length > 1 ? `<select data-cell-image data-version="${version}" aria-label="生成图像">${record.image_urls.map((_, index) => `<option value="${index}" ${index === imageIndex ? "selected" : ""}>图 ${index + 1} / ${record.image_urls.length}</option>`).join("")}</select>` : ""}
    </div>
    <details class="cell-details" data-detail-version="${version}"><summary>详情</summary></details>`;
}

function renderCell(rowIndex, columnIndex, version, imageIndex) {
  return renderResultCell(state.rows[rowIndex].cells[columnIndex], version, imageIndex);
}

function comparisonTableMarkup(rows, { source, columns, split, showGt, headings, versions }) {
  const offline = Boolean(headings);
  const methodCount = columns.length + Number(split) + Number(showGt);
  function header(key, title, orderKey) {
    if (!offline) return columnHeading(key, title, orderKey);
    const heading = headings.get(orderKey || key) || title;
    return `<th scope="col"${orderKey ? ` data-order-key="${escapeHtml(orderKey)}"` : ""}><div class="column-heading"><span class="column-title">${escapeHtml(heading)}</span></div></th>`;
  }
  const occurrences = new Map();
  const methodHeaders = columns.map(({ id, pipeline, editing_mode, config_name, run_id }) => {
    const mode = editingModes[editing_mode];
    const fields = [source?.id, pipeline, config_name, run_id];
    if (mode) fields.push(editing_mode);
    const selection = JSON.stringify(fields);
    const occurrence = occurrences.get(selection) || 0;
    occurrences.set(selection, occurrence + 1);
    const title = [label(pipeline), config_name && configLabel(config_name), mode?.label].filter(Boolean).join(" · ");
    return header(`method:${selection}:${occurrence}`, title, `model:${id}`);
  }).join("");
  return `<table class="comparison-table" data-source="${escapeHtml(source?.id)}" style="--method-count: ${methodCount}"><colgroup><col class="sample-table-col" />${'<col class="method-table-col" />'.repeat(methodCount)}</colgroup><thead><tr>
    ${split ? header("text", "样本文本") + header("inputs", "输入 / 参考图", "inputs") : header("sample", "样本")}
    ${showGt ? header("gt", "GT 参考图", "gt") : ""}${methodHeaders}</tr></thead><tbody>${rows.map((row, rowIndex) => {
    const text = comparisonSampleText(row);
    const taskLabel = text.taskLabel || ({ LightGuidedRelighting: "光源引导的重打光", LightGuidedVideoRelighting: "光源引导的视频重打光" })[row.task_type] || row.task_type;
    return `<tr data-copy-row="${escapeHtml(row.case_id)}">
    <td class="sample-column" data-copy-column="${split ? "text" : "sample"}"><div class="sample-label-line">${offline ? "" : copySelector("row", row.case_id, text.label)}<strong>${escapeHtml(text.label)}</strong></div><div class="row-tags"><span>${escapeHtml(taskLabel)}</span>${source?.subsets?.length ? `<span>${escapeHtml(row.source_label)}</span>` : ""}${row.match_kind === "unresolved" ? '<span class="warning-tag">待分组</span>' : ""}${row.match_kind === "manual" ? '<span>手动分组</span>' : ""}${row.different_inputs ? '<span class="warning-tag" title="这些结果的输入内容不同，可展开各单元格详情核对">输入不同</span>' : ""}</div>${promptMarkup(row.prompt, sampleChinese(row, text), { fold: true })}${split ? "" : imageButtons(row.reference_urls)}</td>
    ${split ? inputColumn(row.reference_urls) : ""}
    ${showGt ? `<td class="gt-column" data-order-key="gt">${row.gt_url ? imageButton(row.gt_url, "GT 参考图", 384, "cell-image-button") : '<div class="cell-missing">—</div>'}</td>` : ""}
    ${columns.map((column, columnIndex) => {
      const [version, imageIndex] = versions?.get(`${row.case_id}/${columnIndex}`) || [0, 0];
      const result = renderResultCell(row.cells[columnIndex], version, imageIndex, offline);
      return `<td data-order-key="model:${column.id}" data-row="${rowIndex}" data-cell-column="${columnIndex}">${result}</td>`;
    }).join("")}</tr>`;
  }).join("")}</tbody></table>`;
}

function renderMatrix() {
  if (columnDrag?.surface === matrix) finishColumnDrag();
  if (!state.rows.length) {
    matrix.innerHTML = '<div class="compare-empty">暂无匹配的生成结果</div>';
    measureMatrixScroll();
    syncCopySelection();
    return;
  }
  matrix.innerHTML = comparisonTableMarkup(state.rows, {
    source: currentSource(), columns: state.columns, split: presentation.sampleLayout === "split",
    showGt: presentation.showGt && state.rows.some(row => row.gt_url),
  });
  translatePrompts(matrix);
  const layout = columnLayout();
  if (layout) applyColumnOrder(matrix.querySelector("table"), currentColumnOrder(layout));
  measureMatrixScroll();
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
  const source = currentSource().id;
  const query = $("#queryInput").value;
  const localizedIds = localizedLightingCaseIds(source, query).filter(id => state.selected === null || state.selected.has(id));
  return {
    source,
    ...relightFilters(),
    columns: state.columns.map(({ pipeline, editing_mode, config_name, run_id }) => ({ pipeline, editing_mode, config_name, run_id })),
    ...subsetFilters(),
    sample_ids: localizedIds.length ? localizedIds : [...(state.selected || [])],
    query: localizedIds.length ? "" : query, only_common: presentation.onlyCommon, page, page_size: pageSize,
  };
}

async function comparisonCanvas(includeLabels, selection = null, includeTable = false) {
  if (!state.rows.length) throw new Error("暂无可用的对比结果");
  const source = currentSource(), query = comparisonQuery(1, 50);
  const methods = state.columns.map(column => ({ ...column }));
  const modelKeys = new Map(methods.map(({ id }, index) => [`model:${id}`, index]));
  const order = currentColumnOrder(columnLayout());
  const splitInputs = presentation.sampleLayout === "split", showGt = presentation.showGt;
  const headings = new Map(Array.from(matrix.querySelectorAll("th[data-copy-column]"), header => {
    const { headingKey, defaultTitle } = header.querySelector("[data-heading-key]").dataset;
    return [header.dataset.copyColumn, presentation.titles[headingKey] || defaultTitle];
  }));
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
  const keys = splitInputs ? ["text", ...order] : ["sample", ...order.filter(key => key !== "inputs")];
  function referenceColumns(count, title) {
    return Array.from({ length: count }, (_, index) => ({
      key: "inputs", referenceIndex: index, title: index ? `${title} ${index + 1}` : title,
    }));
  }
  const columns = keys
    .filter(key => (key !== "gt" || gtAvailable) && (selection?.axis !== "column" || selection.values.has(key)))
    .flatMap(key => {
      const title = headings.get(key);
      if (key === "sample") return [{ key: "text", title: title || "样本" }, ...referenceColumns(inputCount, "输入 / 参考图")];
      if (key === "inputs") return referenceColumns(Math.max(1, inputCount), title || "输入 / 参考图");
      if (key === "text") return [{ key, title: title || "样本文本" }];
      if (key === "gt") return [{ key, title: title || "GT 参考图" }];
      return [{ key, title: title || label(methods[modelKeys.get(key)].pipeline) }];
    });
  const imageCell = (url, provenance) => url ? { kind: "image", url, provenance } : { kind: "empty" };
  const layout = {
    title: `${source.label} · 结果对比`.slice(0, 120),
    column_labels: columns.map(column => column.title.slice(0, 120)),
    rows: rows.map(row => {
      const text = comparisonSampleText(row);
      return {
        label: includeLabels ? text.label.slice(0, 200) : "",
        cells: columns.map(({ key, referenceIndex }) => {
          if (key === "text") return {
            kind: "text", text: [text.label, row.prompt].filter(Boolean).join("\n").slice(0, 10000),
            provenance: { role: "sample_text", prompt_prefix: text.label, prompt_original: row.prompt || "",
              prompt_zh: sampleChinese(row, text) || "" },
          };
          if (key === "inputs") {
            return imageCell(row.reference_urls[referenceIndex], { role: "input", source: row.source, sample_id: row.label });
          }
          if (key === "gt") return imageCell(row.gt_url, { role: "gt", source: row.source, sample_id: row.label });
          const index = modelKeys.get(key);
          const [version, imageIndex] = versions.get(`${row.case_id}/${index}`) || [0, 0];
          const record = row.cells[index]?.[version];
          return record ? imageCell(record.image_urls[imageIndex], {
            role: "output", pipeline: record.pipeline, config_name: record.config_name,
            run_id: record.run_id, sample_id: record.sample_id, source: record.source, result_id: record.result_id || "",
            prompt: record.prompt || "", prompt_zh: record.prompt_zh || "", negative_prompt: record.negative_prompt || "",
            generation_prompt: record.generation_prompt || record.prompt || "", editing_mode: record.editing_mode || "",
          }) : { kind: "empty" };
        }),
      };
    }),
  };
  if (includeTable) {
    const template = document.createElement("template");
    template.innerHTML = comparisonTableMarkup(rows, {
      source, columns: methods, split: splitInputs, showGt: gtAvailable, headings, versions,
    });
    applyColumnOrder(template.content.querySelector("table"), order);
    await translatePrompts(template.content);
    layout.comparisonTable = {
      markup: template.innerHTML,
      styles: [...document.querySelectorAll('link[rel="stylesheet"]')].map(link => new URL(link.href))
        .filter(url => url.origin === location.origin && ["/static/styles.css", "/static/compare.css", "/static/display-prompt.css"].includes(url.pathname))
        .map(url => url.href),
    };
  }
  return layout;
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
    copyCanvasTable(selection.axis, layout.rows, layout.column_labels);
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

function selectSource(requestedColumns = null) {
  state.selected = null; state.page = 1;
  presentation.source = currentSource()?.id || "";
  $("#lightingProbeReport").classList.toggle("hidden", state.sourceId !== "benchmark:auto_relight_test_v1");
  renderSubsetFilters();
  renderRelightControls();
  const available = methods();
  const methodNames = new Set(available.map((method) => method.pipeline));
  const saved = columnLayout()?.columns || [];
  state.columns = requestedColumns || saved.filter((column) => methodNames.has(column.pipeline)).slice(0, maximumColumns);
  columnSequence = Math.max(columnSequence, ...state.columns.map((column) => column.id));
  if (!state.columns.length) {
    const preset = currentSource()?.default_columns?.filter(column => available.some(method =>
      method.pipeline === column.pipeline && method.configs.includes(column.config_name)));
    if (preset?.length) state.columns = preset.map(column => ({ ...column, id: ++columnSequence, run_id: null }));
    else {
      const showAllMethods = relightBenchmarks.has(state.sourceId) || currentSource()?.subsets?.length || state.sourceId === "benchmark:auto_relight_test_v1";
      state.columns = available.slice(0, showAllMethods ? 8 : 2).map((method) => ({ id: ++columnSequence, pipeline: method.pipeline, config_name: null, run_id: null }));
    }
  }
  $("#groupsBtn").disabled = state.sourceId !== "users";
  $("#samplesBtn").disabled = !currentSource();
  renderColumns();
  return loadView();
}

async function refresh(keep = true) {
  const url = new URLSearchParams(location.search);
  const requested = !keep && url.get("source");
  const previous = requested || state.sourceId || presentation.source;
  state.catalog = await api("/api/comparison/catalog");
  const restored = state.catalog.sources.some((source) => source.id === previous);
  state.sourceId = restored ? previous : state.catalog.sources[0]?.id || "";
  if (requested && (url.has("config") || url.get("preset") === "all")) delete presentation.relightFilters[requested];
  renderRelightControls();
  renderSources(state.catalog.sources, state.sourceId);
  if (restored) {
    if (keep) {
      const valid = new Set(methods().map((method) => method.pipeline));
      state.columns = state.columns.filter((column) => valid.has(column.pipeline));
      if (state.columns.length) { renderSubsetFilters(true); renderColumns(); await loadView(); return; }
    }
  }
  const method = !keep && methods().find(item => item.pipeline === url.get("pipeline"));
  const configs = !keep ? url.getAll("config") : [];
  const requestedColumns = method && configs.length && configs.length <= maximumColumns && configs.every(config => method.configs.includes(config))
    ? configs.map(config => ({ id: ++columnSequence, pipeline: method.pipeline, config_name: config, run_id: null }))
    : null;
  if (!keep && url.get("preset") === "all" && currentSource()?.default_columns?.length) {
    await selectSource(currentSource().default_columns.map(column => ({ ...column, id: ++columnSequence, run_id: null })));
    return;
  }
  await selectSource(requestedColumns);
}

function renderSampleChoices() {
  const query = $("#sampleFilter").value.toLowerCase();
  $("#sampleChoices").innerHTML = state.samples.map(sample => {
    const text = comparisonSampleText(sample);
    const chinese = sampleChinese(sample, text);
    if (!`${sample.label} ${sample.prompt} ${text.label} ${chinese || cachedChinese(sample.prompt)}`.toLowerCase().includes(query)) return "";
    return `<label class="compare-choice"><input type="checkbox" data-sample-key="${escapeHtml(sample.case_id)}" ${state.sampleDraft.has(sample.case_id) ? "checked" : ""} /><span><strong>${escapeHtml(text.label)}</strong>${currentSource()?.subsets?.length ? `<p>${escapeHtml(sample.source_label)}</p>` : ""}${promptMarkup(sample.prompt, chinese, { fold: true })}</span></label>`;
  }).join("");
  translatePrompts($("#sampleChoices"));
  $("#sampleSelectionCount").textContent = `${state.sampleDraft.size} / ${state.samples.length}`;
}

async function openSamples() {
  try {
    const data = await api(`/api/comparison/samples?${new URLSearchParams({ source: currentSource().id, ...subsetFilters(), ...relightFilters() })}`);
    state.samples = data.samples;
    state.sampleDraft = new Set(state.selected === null ? state.samples.map((sample) => sample.case_id) : state.selected);
    $("#sampleFilter").value = ""; renderSampleChoices(); $("#samplesDialog").showModal();
  } catch (error) { showError(error); }
}

function renderGroupChoices() {
  const query = $("#groupFilter").value.toLowerCase();
  $("#groupChoices").innerHTML = state.groupRecords.filter((record) => `${record.pipeline} ${record.prompt} ${record.prompt_zh || cachedChinese(record.prompt)} ${record.label}`.toLowerCase().includes(query)).map((record) => `<label class="compare-choice"><input type="checkbox" data-result-key="${escapeHtml(record.result_id)}" ${state.groupDraft.has(record.result_id) ? "checked" : ""} />${previewImage(record.image_urls[0], "结果缩略图", 55)}<span><strong>${escapeHtml(label(record.pipeline))} · ${escapeHtml(record.label)}</strong>${promptMarkup(record.prompt, record.prompt_zh, { fold: true })}<p>${escapeHtml(dateLabel(record.batch_started_at))} · ${escapeHtml(configLabel(record.config_name))}</p></span></label>`).join("");
  translatePrompts($("#groupChoices"));
}

async function saveGroup(reset) {
  $("#groupError").textContent = "";
  try {
    await api("/api/comparison/group", { result_ids: [...state.groupDraft], name: reset ? null : $("#groupNameInput").value });
    $("#groupsDialog").close(); state.selected = null; state.page = 1; await refresh();
  } catch (error) { $("#groupError").textContent = error.message; }
}

function changeSource(id) {
  if (!id || id === state.sourceId) return;
  state.sourceId = id;
  renderSources(state.catalog.sources, id);
  selectSource();
}
const renderSources = mountComparisonSources($("#comparisonSourcePicker"), id => {
  if (id === relightComparisonSource) {
    const available = relightSources();
    id = (available.find(source => source.id === presentation.relightBenchmark) || available[0])?.id;
  }
  changeSource(id);
});
$("#relightBenchmarkSelect").addEventListener("change", event => changeSource(event.target.value));
for (const [id, key] of [["relightVersionSelect", "prompt_version"], ["relightModeSelect", "editing_mode"]]) {
  $("#" + id).addEventListener("change", event => {
    const value = event.target.value;
    presentation.relightFilters[state.sourceId] = { ...relightFilters(),
      [key]: key === "prompt_version" ? Number(value) || null : value || null };
    selectSource();
  });
}
$("#subsetGroupSelect").addEventListener("change", () => {
  $("#subsetSelect").value = ""; renderSubsetFilters(true);
  state.selected = null; state.page = 1; loadView();
});
$("#subsetSelect").addEventListener("change", () => { state.selected = null; state.page = 1; loadView(); });
$("#addMethodBtn").addEventListener("click", () => {
  if (state.columns.length >= maximumColumns || !methods().length) return;
  const unused = methods().find((method) => !state.columns.some((column) => column.pipeline === method.pipeline)) || methods()[0];
  state.columns.push({ id: ++columnSequence, pipeline: unused.pipeline, config_name: null, run_id: null });
  renderColumns(); loadView();
});
$("#methodColumns").addEventListener("change", (event) => {
  const name = event.target.dataset.methodField;
  if (!name) return;
  const column = state.columns[Number(event.target.closest("[data-column]").dataset.column)];
  column[name] = event.target.value || null;
  if (name === "pipeline") { column.editing_mode = null; column.config_name = null; }
  if (name !== "run_id") column.run_id = null;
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
      selector.dataset.copyAxis === "column" || event.ctrlKey || event.metaKey);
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
for (const surface of [matrix, methodColumns]) {
  function moveAndFocus(header, target, scroll) {
    const key = header.dataset.orderKey;
    if (!moveColumn(surface, key, target.dataset.orderKey)) return;
    const moved = surface === methodColumns ? surface.querySelector(`[data-order-key="${CSS.escape(key)}"]`) : header;
    moved?.querySelector(".column-drag-handle").focus({ preventScroll: true });
    if (scroll) moved?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }
  surface.addEventListener("pointerdown", event => {
    const handle = event.target.closest(".column-drag-handle");
    if (!handle || event.button !== 0 || columnDrag) return;
    const header = handle.closest("[data-order-key]");
    event.preventDefault();
    handle.focus({ preventScroll: true });
    handle.setPointerCapture(event.pointerId);
    columnDrag = {
      surface, header, handle, pointerId: event.pointerId,
      x: event.clientX, y: event.clientY, target: null, frame: null,
    };
    header.classList.add("column-dragging");
    surface.classList.add("is-dragging-column");
  });
  surface.addEventListener("pointermove", event => {
    if (columnDrag?.pointerId !== event.pointerId) return;
    columnDrag.x = event.clientX;
    columnDrag.y = event.clientY;
    if (columnDrag.frame === null) columnDrag.frame = requestAnimationFrame(columnDragFrame);
  });
  surface.addEventListener("pointerup", event => {
    const drag = columnDrag;
    if (drag?.pointerId !== event.pointerId) return;
    drag.x = event.clientX;
    drag.y = event.clientY;
    updateColumnDragTarget();
    const target = drag.target;
    finishColumnDrag();
    if (target) moveAndFocus(drag.header, target, false);
  });
  for (const type of ["pointercancel", "lostpointercapture"]) {
    surface.addEventListener(type, event => {
      if (columnDrag?.pointerId === event.pointerId) finishColumnDrag();
    });
  }
  surface.addEventListener("keydown", event => {
    if (event.key === "Escape" && columnDrag) finishColumnDrag();
    const handle = event.target.closest(".column-drag-handle");
    if (!handle || !["ArrowLeft", "ArrowRight"].includes(event.key)) return;
    event.preventDefault();
    const header = handle.closest("[data-order-key]");
    const target = event.key === "ArrowLeft" ? header.previousElementSibling : header.nextElementSibling;
    if (target?.dataset.orderKey) moveAndFocus(header, target, true);
  });
}
$("#matrixViewport").addEventListener("toggle", (event) => {
  const details = event.target;
  if (!details.matches(".cell-details[open]") || details.childElementCount > 1) return;
  const cell = details.closest("[data-row]");
  if (!cell) return;
  const record = state.rows[Number(cell.dataset.row)].cells[Number(cell.dataset.cellColumn)][Number(details.dataset.detailVersion)];
  details.insertAdjacentHTML("beforeend", resultDetailsMarkup(record));
  translatePrompts(details);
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
  label: name => configLabel(label(name)),
  escapeHtml,
});
mountBoardExport(() => comparisonCanvas(true, null, true));
try { await refresh(false); } catch (error) { showError(error); $("#matrixViewport").innerHTML = '<div class="compare-empty">加载失败，请刷新</div>'; }
