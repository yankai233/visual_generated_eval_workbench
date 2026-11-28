// Compose source images directly; editor controls and card styling never enter the export.
import { bulbImageUrl, bulbStyle } from "./canvas-board-bulbs.js?v=3";
import { BOARD_FONTS, boardTextStyle, loadBoardFonts } from "./canvas-board-typography.js?v=4";
import { rowLabelBox, LABEL_STEP } from "./canvas-board-label.js?v=2";
import { hasBoardMarkdown, renderMarkdownImage } from "./canvas-board-markdown.js?v=2";
import { comparisonExportTable, composeBoardHtml } from "./canvas-board-html.js?v=3";

const exportDialog = `<dialog id="boardExportDialog" aria-labelledby="boardExportTitle">
    <div class="export-heading"><h2 id="boardExportTitle">导出画布</h2><button id="closeBoardExportBtn" class="secondary-button">关闭 ×</button></div>
    <div class="export-options">
      <label>格式与质量 <select id="exportQuality"><option value="png">PNG · 无损</option><option value="0.95">JPEG · 高</option><option value="0.85">JPEG · 均衡</option><option value="0.68">JPEG · 小文件</option><option value="html">HTML · 离线网页</option></select></label>
      <label>图片高度 <select id="exportImageHeight"><option value="512">512 px</option><option value="768" selected>768 px</option><option value="1024">1024 px</option><option value="1536">1536 px</option></select></label>
      <label>统一比例 <select id="exportAspectRatio"><option value="0.8" selected>4:5</option><option value="0.6666666666666666">2:3</option><option value="1">1:1</option><option value="1.5">3:2</option></select></label>
      <label>显示方式 <select id="exportFit"><option value="contain" selected>完整显示 · 等比留白</option><option value="cover">铺满图框 · 裁剪边缘</option></select></label>
      <label>图间距 <select id="exportGap"><option value="0">无间距</option><option value="6" selected>紧凑 · 6 px</option><option value="12">12 px</option><option value="24">24 px</option></select></label>
      <label class="export-text-option"><input id="exportColumnLabels" type="checkbox" checked />保留列名</label>
      <label class="export-text-option"><input id="exportIncludeText" type="checkbox" />保留行标题/图注</label>
      <label>文字大小 <select id="exportTextScale"><option value="0.8">较小</option><option value="1" selected>标准</option><option value="1.3">较大</option><option value="1.6">大</option></select></label>
    </div>
    <div class="export-preview"><div id="boardExportTablePreview" class="export-table-preview" hidden></div><div class="export-preview-sheet"><canvas id="boardExportPreview" role="img" aria-label="画布实时预览" hidden></canvas><div id="boardExportTextEditors"></div></div></div>
    <div class="export-footer"><div class="export-file-info"><span id="boardExportStatus" role="status"></span><strong id="boardExportSize" aria-live="polite"></strong></div><button id="downloadBoardBtn" class="primary-button" disabled>下载 PNG</button></div>
  </dialog>`;

async function loadImage(cell) {
  const url = await bulbImageUrl(cell.url, bulbStyle(cell));
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error("有图片加载失败，请检查画布后重试"));
    image.src = url;
  });
}

function wrappedText(context, value, width) {
  const lines = [];
  for (const paragraph of String(value).split("\n")) {
    let line = "";
    for (const character of paragraph) {
      if (line && context.measureText(line + character).width > width) { lines.push(line); line = ""; }
      line += character;
    }
    lines.push(line);
  }
  return lines;
}

async function renderBoardCanvas(board, { imageHeight = 768, gap = 6, includeText = false, includeColumnLabels = true, aspectRatio = 4 / 5,
  fit = "contain", textScale = 1, isCurrent = () => true, liveCanvas, onProgress = () => {}, rasterize = true } = {}) {
  const rows = board.rows.map(row => ({
    ...row,
    entries: row.cells.map(cell => ({ ...cell })),
  }));
  const showColumnLabels = includeColumnLabels && board.column_labels?.some(label => label.trim());
  if (showColumnLabels || includeText || rows.some(row => row.entries.some(entry => entry.kind === "text"))) await loadBoardFonts(board);
  if (!isCurrent()) throw new DOMException("导出预览已更新", "AbortError");
  const visible = rows;
  if (!visible.length) throw new Error("画布中没有可导出的图片");
  const padding = gap;
  const columns = Math.max(1, ...visible.map(row => row.entries.length));
  const cellWidth = Math.round(imageHeight * aspectRatio);
  const fontSize = Math.max(20, Math.round(imageHeight * .065 * textScale));
  const measurement = document.createElement("canvas").getContext("2d");
  if (!measurement) throw new Error("浏览器无法测量文字");
  function typography(item, kind, value, width, padding, show = includeText || kind === "text") {
    const style = boardTextStyle(board, item, kind);
    const size = Math.max(1, Math.round(style.font_size * imageHeight / (board.cell_width || 240) * textScale));
    const font = `${kind === "row_label" || kind === "column_label" ? 600 : 400} ${size}px ${BOARD_FONTS[style.font_family].family}`;
    measurement.font = font;
    return { ...style, size, font, lineHeight: Math.ceil(size * 1.4), padding,
      lines: show && String(value ?? "").trim() ? wrappedText(measurement, value, Math.max(1, width - padding * 2)) : [] };
  }
  const contentWidth = columns * cellWidth + (columns - 1) * gap;
  const columnHeadings = showColumnLabels
    ? board.column_labels.slice(0, columns).map(label => typography(null, "column_label", label, cellWidth, 8, true))
    : [];
  const headingHeight = Math.max(0, ...columnHeadings.map(text => text.lines.length * text.lineHeight));
  let totalHeight = padding + (headingHeight ? headingHeight + 16 : 0);
  for (const row of visible) {
    // Every image uses exactly the same frame, across all rows and columns.
    row.height = imageHeight;
    row.width = Math.max(cellWidth, row.entries.length * cellWidth + (row.entries.length - 1) * gap);
    const box = rowLabelBox(row);
    const step = LABEL_STEP * imageHeight / (board.cell_width || 240);
    row.labelX = row.label_box ? box.column * (cellWidth + gap) : 0;
    row.labelWidth = row.label_box ? box.columns * cellWidth + (box.columns - 1) * gap : row.width;
    row.labelText = typography(row, "row_label", row.label, row.labelWidth, 6);
    row.labelOffset = row.label_box ? box.offset * step : 0;
    row.labelBoxHeight = row.label_box ? box.lines * step : row.labelText.lines.length * row.labelText.lineHeight + 12;
    row.labelHeight = row.labelText.lines.length ? row.labelOffset + row.labelBoxHeight : 0;
    for (const entry of row.entries) entry.captionText = typography(entry, "caption", entry.caption, cellWidth, 8);
    row.captionHeight = Math.max(0, ...row.entries.map(entry => entry.captionText.lines.length ? entry.captionText.lines.length * entry.captionText.lineHeight + 16 : 0));
    row.top = totalHeight;
    totalHeight += row.labelHeight + row.height + row.captionHeight + gap;
  }
  const totalWidth = Math.ceil(contentWidth + padding * 2);
  totalHeight = Math.ceil(totalHeight);
  const scale = Math.min(1, 16000 / totalWidth, 16000 / totalHeight, Math.sqrt(64_000_000 / (totalWidth * totalHeight)));
  const width = Math.max(1, Math.round(totalWidth * scale));
  const height = Math.max(1, Math.round(totalHeight * scale));
  let canvas, context;
  if (rasterize) {
    canvas = typeof OffscreenCanvas === "function" && OffscreenCanvas.prototype.convertToBlob
      ? new OffscreenCanvas(width, height)
      : Object.assign(document.createElement("canvas"), { width, height });
    context = canvas.getContext("2d", { alpha: false });
    if (!context) throw new Error("浏览器无法创建导出图像");
  }
  function prepareContext(ctx, scaleX, scaleY, background) {
    ctx.fillStyle = background;
    ctx.fillRect(0, 0, ctx.canvas.width, ctx.canvas.height);
    ctx.scale(scaleX, scaleY);
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = "high";
    ctx.textBaseline = "top";
  }
  if (context) prepareContext(context, scale, scale, "white");
  let liveContext;
  if (liveCanvas) {
    const previewScale = Math.min(1, 1100 / width, Math.sqrt(1_500_000 / (width * height)));
    liveCanvas.width = Math.max(1, Math.round(width * previewScale));
    liveCanvas.height = Math.max(1, Math.round(height * previewScale));
    liveCanvas.style.width = `${width}px`;
    liveContext = liveCanvas.getContext("2d", { alpha: false });
    if (liveContext) {
      prepareContext(liveContext, liveCanvas.width * scale / width, liveCanvas.height * scale / height, "#f0f3f1");
      liveContext.fillStyle = "white";
      liveContext.fillRect(0, 0, totalWidth, visible[0].top);
    }
  }
  function drawText(context, text, x, y, width, color) {
    context.font = text.font; context.textAlign = text.align; context.fillStyle = color;
    const anchor = text.align === "center" ? x + width / 2 : text.align === "right" ? x + width - text.padding : x + text.padding;
    text.lines.forEach((line, index) => context.fillText(line, anchor, y + index * text.lineHeight));
  }
  for (const ctx of [context, liveContext].filter(Boolean)) {
    columnHeadings.forEach((text, index) => {
      const y = padding + 8 + (headingHeight - text.lines.length * text.lineHeight) / 2;
      drawText(ctx, text, padding + index * (cellWidth + gap), y, cellWidth, "#17231d");
    });
  }
  const textSlots = visible.flatMap(row => row.entries.flatMap((entry, index) => {
    if (entry.kind !== "text" && entry.kind !== "empty") return [];
    const text = entry.bodyText = typography(entry, "text", entry.text, cellWidth, 16);
    return [{ id: entry.id, value: entry.text || "", x: (padding + index * (cellWidth + gap)) * scale,
      y: (row.top + row.labelHeight) * scale, width: cellWidth * scale, height: row.height * scale,
      fontSize: text.size * scale, align: entry.kind === "empty" ? "center" : text.align, fontFamily: BOARD_FONTS[text.font_family].family }];
  }));
  const result = { canvas, width, height, textSlots, cellWidth: Math.round(cellWidth * scale),
    cellHeight: Math.round(imageHeight * scale), fontSize: Math.round(fontSize * scale) };
  onProgress(result, 0, visible.length);
  function drawRow(context, row, images) {
    let x = padding;
    const y = row.top + row.labelHeight;
    if (row.labelHeight) {
      const left = x + row.labelX, top = row.top + row.labelOffset;
      const inset = Math.max(2, (row.labelBoxHeight - row.labelText.lines.length * row.labelText.lineHeight) / 2);
      context.save();
      context.beginPath(); context.rect(left, top, row.labelWidth, row.labelBoxHeight); context.clip();
      drawText(context, row.labelText, left, top + inset, row.labelWidth, "#17231d");
      context.restore();
    }
    for (const [index, entry] of row.entries.entries()) {
      const width = cellWidth;
      const image = images[index];
      if (image && entry.kind === "image") {
        const sourceWidth = image.naturalWidth, sourceHeight = image.naturalHeight;
        if (fit === "cover") {
          const factor = Math.max(width / sourceWidth, row.height / sourceHeight);
          const cropWidth = width / factor, cropHeight = row.height / factor;
          context.drawImage(image, (sourceWidth - cropWidth) / 2, (sourceHeight - cropHeight) / 2,
            cropWidth, cropHeight, x, y, width, row.height);
        } else {
          const factor = Math.min(width / sourceWidth, row.height / sourceHeight);
          const drawWidth = sourceWidth * factor, drawHeight = sourceHeight * factor;
          context.drawImage(image, x + (width - drawWidth) / 2, y + (row.height - drawHeight) / 2, drawWidth, drawHeight);
        }
      }
      if (entry.kind === "text") {
        const text = entry.bodyText;
        if (image) {
          context.drawImage(image, x, y, width, row.height);
        } else {
          context.save(); context.beginPath(); context.rect(x, y, width, row.height); context.clip();
          drawText(context, text, x, y + Math.max(16, (row.height - text.lines.length * text.lineHeight) / 2), width, "#24362b");
          context.restore();
        }
      }
      if (row.captionHeight) {
        drawText(context, entry.captionText, x, y + row.height + 8, width, "#34443b");
      }
      x += width + gap;
    }
  }
  const batchSize = Math.max(1, Math.min(6, Math.floor(16 / columns)));
  function loadEntry(entry) {
    if (entry.kind === "image") return loadImage(entry);
    if (entry.kind === "text" && hasBoardMarkdown(entry.text)) {
      return renderMarkdownImage(entry.text, cellWidth, imageHeight, entry.bodyText).catch(() => null);
    }
    return null;
  }
  for (let start = 0; start < visible.length; start += batchSize) {
    if (!isCurrent()) throw new DOMException("导出预览已更新", "AbortError");
    const batch = visible.slice(start, start + batchSize);
    const images = await Promise.all(batch.map(row => Promise.all(row.entries.map(loadEntry))));
    if (!isCurrent()) throw new DOMException("导出预览已更新", "AbortError");
    batch.forEach((row, index) => {
      if (context) drawRow(context, row, images[index]);
      if (liveContext) {
        liveContext.fillStyle = "white";
        liveContext.fillRect(0, row.top, totalWidth, row.labelHeight + row.height + row.captionHeight + gap);
        drawRow(liveContext, row, images[index]);
      }
    });
    onProgress(result, start + batch.length, visible.length);
  }
  return result;
}

async function encodeInWorker(canvas, type, quality, signal) {
  signal?.throwIfAborted();
  const bitmap = await createImageBitmap(canvas);
  let worker, abort;
  try {
    signal?.throwIfAborted();
    worker = new Worker(new URL("./canvas-board-encode-worker.js?v=1", import.meta.url));
    return await new Promise((resolve, reject) => {
      worker.onmessage = ({ data }) => {
        if (data instanceof Blob) resolve(data);
        else reject(new Error(data.error));
      };
      worker.onerror = reject;
      abort = () => reject(signal.reason);
      signal?.addEventListener("abort", abort, { once: true });
      worker.postMessage({ bitmap, type, quality }, [bitmap]);
    });
  } finally {
    if (abort) signal?.removeEventListener("abort", abort);
    worker?.terminate();
    bitmap.close();
  }
}

async function encodeBoardCanvas(canvas, mimeType, quality, signal) {
  if (canvas.convertToBlob && typeof Worker === "function" && typeof createImageBitmap === "function") {
    try { return await encodeInWorker(canvas, mimeType, quality, signal); }
    catch { signal?.throwIfAborted(); }
  }
  const blob = canvas.convertToBlob
    ? await canvas.convertToBlob({ type: mimeType, quality })
    : await new Promise(resolve => canvas.toBlob(resolve, mimeType, quality));
  if (!blob) throw new Error("导出失败，请减小图片高度后重试");
  return blob;
}

export async function composeBoardImage(board, options = {}) {
  const { canvas, ...result } = await renderBoardCanvas(board, options);
  const blob = await encodeBoardCanvas(canvas, options.mimeType || "image/png", options.quality);
  return { ...result, blob };
}

export function mountBoardExport(getLayout, updateTextCell) {
  const $ = selector => document.querySelector(selector);
  document.body.insertAdjacentHTML("beforeend", exportDialog);
  const dialog = $("#boardExportDialog");
  const editors = $("#boardExportTextEditors");
  const previewCanvas = $("#boardExportPreview");
  const tablePreview = $("#boardExportTablePreview");
  const imageLayoutOptions = ["#exportImageHeight", "#exportAspectRatio", "#exportFit", "#exportGap", "#exportIncludeText"]
    .map(selector => $(selector).closest("label"));
  let downloadUrl = null, snapshot = null, drawing = null, encoding, sequence = 0, textTimer, extension = "png";
  function renderTextEditors(result) {
    if (!updateTextCell) return;
    const ids = new Set(result.textSlots.map(slot => slot.id));
    const existing = new Map();
    for (const editor of [...editors.children]) {
      if (ids.has(editor.dataset.cellId)) existing.set(editor.dataset.cellId, editor);
      else editor.remove();
    }
    const previewWidth = previewCanvas.getBoundingClientRect().width;
    const inputs = [];
    for (const slot of result.textSlots) {
      let editor = existing.get(slot.id);
      if (!editor) {
        editor = document.createElement("div"); editor.className = "export-text-slot"; editor.dataset.cellId = slot.id;
        const input = document.createElement("textarea"); input.maxLength = 10000; input.rows = 1;
        input.setAttribute("aria-label", "导出格子文字");
        editor.onclick = event => { if (event.target === editor) input.focus(); };
        input.oninput = () => {
          updateTextCell(slot.id, input.value);
          snapshot = structuredClone(getLayout());
          drawing = null;
          encoding?.abort();
          sequence++; $("#downloadBoardBtn").disabled = true;
          $("#boardExportSize").textContent = "";
          clearTimeout(textTimer); textTimer = setTimeout(preview, 250);
        };
        editor.append(input); editors.append(editor);
      }
      Object.assign(editor.style, { left: `${slot.x / result.width * 100}%`, top: `${slot.y / result.height * 100}%`,
        width: `${slot.width / result.width * 100}%`, height: `${slot.height / result.height * 100}%` });
      const input = editor.firstElementChild;
      if (document.activeElement !== input) input.value = slot.value;
      Object.assign(input.style, { fontSize: `${slot.fontSize * previewWidth / result.width}px`,
        textAlign: slot.align, fontFamily: slot.fontFamily });
      input.style.height = "0px";
      inputs.push(input);
    }
    const heights = inputs.map(input => input.scrollHeight);
    inputs.forEach((input, index) => { input.style.height = `${heights[index]}px`; });
  }
  async function preview() {
    if (!snapshot) return;
    clearTimeout(textTimer);
    const current = ++sequence;
    encoding?.abort();
    $("#downloadBoardBtn").disabled = true;
    $("#boardExportSize").textContent = "";
    const quality = $("#exportQuality").value;
    const html = quality === "html";
    const tableHtml = html && Boolean(snapshot.comparisonTable);
    const settings = {
      imageHeight: Number($("#exportImageHeight").value), gap: Number($("#exportGap").value), includeText: $("#exportIncludeText").checked,
      includeColumnLabels: $("#exportColumnLabels").checked,
      aspectRatio: Number($("#exportAspectRatio").value), fit: $("#exportFit").value,
      textScale: Number($("#exportTextScale").value),
    };
    const key = JSON.stringify({ ...settings, html });
    for (const option of imageLayoutOptions) option.hidden = tableHtml;
    tablePreview.hidden = !tableHtml;
    if (tableHtml) {
      if (drawing?.key !== key) {
        drawing = { key };
        previewCanvas.hidden = true;
        editors.replaceChildren();
        tablePreview.style.setProperty("--table-text-scale", settings.textScale);
        tablePreview.replaceChildren(comparisonExportTable(snapshot, settings.includeColumnLabels));
      }
      $("#boardExportStatus").textContent = "正在打包 HTML…";
    } else if (drawing?.key !== key) {
      const job = { key };
      drawing = job;
      $("#boardExportStatus").textContent = "正在准备实时预览…";
      job.promise = renderBoardCanvas(snapshot, {
        ...settings, rasterize: !html, liveCanvas: previewCanvas, isCurrent: () => drawing === job && dialog.open,
        onProgress(result, done, total) {
          if (done === 0) {
            previewCanvas.hidden = false;
            renderTextEditors(result);
          }
          $("#boardExportStatus").textContent = html && done === total
            ? "预览已就绪 · 正在打包 HTML…"
            : `正在预览 · ${done} / ${total} 行`;
        },
      });
    }
    const job = drawing;
    encoding = new AbortController();
    const { signal } = encoding;
    try {
      const [result, htmlBlob] = await Promise.all([
        tableHtml ? null : job.promise,
        html ? composeBoardHtml(snapshot, settings, signal) : null,
      ]);
      if (current !== sequence || !dialog.open) return;
      if (!html) $("#boardExportStatus").textContent = `预览已就绪 · 正在生成 ${quality === "png" ? "PNG" : "JPEG"} 文件…`;
      const blob = htmlBlob || await encodeBoardCanvas(result.canvas, quality === "png" ? "image/png" : "image/jpeg",
        quality === "png" ? undefined : Number(quality), signal);
      if (current !== sequence || !dialog.open) return;
      const previousUrl = downloadUrl;
      downloadUrl = URL.createObjectURL(blob);
      if (previousUrl) URL.revokeObjectURL(previousUrl);
      const format = html ? "HTML" : blob.type === "image/jpeg" ? "JPEG" : "PNG";
      extension = html ? "html" : format === "JPEG" ? "jpg" : "png";
      $("#boardExportStatus").textContent = html ? "HTML · 图片已内嵌 · 可离线打开"
        : `${result.width} × ${result.height} 像素 · 单图 ${result.cellWidth} × ${result.cellHeight} · ${format}`;
      const mb = blob.size / 1_000_000;
      $("#boardExportSize").textContent = mb < 0.01 ? "< 0.01 MB" : `${mb.toFixed(2)} MB`;
      $("#downloadBoardBtn").textContent = `下载 ${format}`;
      $("#downloadBoardBtn").disabled = false;
    } catch (error) {
      if (current === sequence) {
        if (drawing === job) drawing = null;
        $("#boardExportStatus").textContent = error.message;
      }
    }
  }
  $("#exportBoardBtn").onclick = async () => {
    const current = ++sequence;
    snapshot = drawing = null;
    $("#boardExportStatus").textContent = "正在整理画布…";
    $("#boardExportSize").textContent = "";
    $("#downloadBoardBtn").disabled = true;
    dialog.showModal();
    try {
      const layout = await getLayout();
      if (current !== sequence || !dialog.open) return;
      snapshot = structuredClone(layout);
      $("#exportColumnLabels").disabled = !snapshot.column_labels?.some(label => label.trim());
      await preview();
    } catch (error) {
      if (current === sequence && dialog.open) $("#boardExportStatus").textContent = error.message;
    }
  };
  for (const id of ["exportQuality", "exportImageHeight", "exportGap", "exportColumnLabels", "exportIncludeText", "exportAspectRatio", "exportFit", "exportTextScale"]) $("#" + id).onchange = preview;
  $("#closeBoardExportBtn").onclick = () => dialog.close();
  dialog.addEventListener("close", () => {
    sequence++; clearTimeout(textTimer); editors.replaceChildren();
    encoding?.abort();
    previewCanvas.hidden = true;
    previewCanvas.width = previewCanvas.height = 1;
    previewCanvas.style.removeProperty("width");
    tablePreview.hidden = true;
    tablePreview.replaceChildren();
    for (const option of imageLayoutOptions) option.hidden = false;
    if (downloadUrl) URL.revokeObjectURL(downloadUrl);
    downloadUrl = null; snapshot = drawing = null;
  });
  $("#downloadBoardBtn").onclick = () => {
    if (!downloadUrl) return;
    const link = document.createElement("a");
    link.href = downloadUrl; link.download = `${snapshot.title.replace(/[\\/:*?"<>|]/g, "_") || "画布"}.${extension}`;
    document.body.append(link); link.click(); link.remove();
  };
}
