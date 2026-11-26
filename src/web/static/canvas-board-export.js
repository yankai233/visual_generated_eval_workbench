// Compose source images directly; editor controls and card styling never enter the export.
import { bulbImageUrl, bulbStyle } from "./canvas-board-bulbs.js?v=3";
import { BOARD_FONTS, boardTextStyle, loadBoardFonts } from "./canvas-board-typography.js?v=3";
import { rowLabelBox, LABEL_STEP } from "./canvas-board-label.js?v=2";

const exportDialog = `<dialog id="boardExportDialog" aria-labelledby="boardExportTitle">
    <div class="export-heading"><h2 id="boardExportTitle">导出画布</h2><button id="closeBoardExportBtn" class="secondary-button">关闭 ×</button></div>
    <div class="export-options">
      <label>质量 <select id="exportQuality"><option value="png">PNG · 无损</option><option value="0.95">JPEG · 高</option><option value="0.85">JPEG · 均衡</option><option value="0.68">JPEG · 小文件</option></select></label>
      <label>图片高度 <select id="exportImageHeight"><option value="512">512 px</option><option value="768" selected>768 px</option><option value="1024">1024 px</option><option value="1536">1536 px</option></select></label>
      <label>统一比例 <select id="exportAspectRatio"><option value="0.8" selected>4:5</option><option value="0.6666666666666666">2:3</option><option value="1">1:1</option><option value="1.5">3:2</option></select></label>
      <label>显示方式 <select id="exportFit"><option value="contain" selected>完整显示 · 等比留白</option><option value="cover">铺满图框 · 裁剪边缘</option></select></label>
      <label>图间距 <select id="exportGap"><option value="0">无间距</option><option value="6" selected>紧凑 · 6 px</option><option value="12">12 px</option><option value="24">24 px</option></select></label>
      <label class="export-text-option"><input id="exportIncludeText" type="checkbox" />保留行标题/图注</label>
      <label>文字大小 <select id="exportTextScale"><option value="0.8">较小</option><option value="1" selected>标准</option><option value="1.3">较大</option><option value="1.6">大</option></select></label>
    </div>
    <div class="export-preview"><div class="export-preview-sheet"><img id="boardExportPreview" alt="纯图片拼图预览" /><div id="boardExportTextEditors"></div></div></div>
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

export async function composeBoardImage(board, { imageHeight = 768, gap = 6, includeText = false, aspectRatio = 4 / 5,
  fit = "contain", textScale = 1, mimeType = "image/png", quality, isCurrent = () => true } = {}) {
  const rows = board.rows.map(row => ({
    ...row,
    entries: row.cells.map(cell => ({ ...cell })),
  }));
  if (includeText || rows.some(row => row.entries.some(entry => entry.kind === "text"))) await loadBoardFonts(board);
  const visible = rows;
  if (!visible.length) throw new Error("画布中没有可导出的图片");
  const padding = gap;
  const columns = Math.max(1, ...visible.map(row => row.entries.length));
  const cellWidth = Math.round(imageHeight * aspectRatio);
  const fontSize = Math.max(20, Math.round(imageHeight * .065 * textScale));
  const measurement = document.createElement("canvas").getContext("2d");
  if (!measurement) throw new Error("浏览器无法测量文字");
  function typography(item, kind, value, width, padding) {
    const style = boardTextStyle(board, item, kind);
    const size = Math.max(1, Math.round(style.font_size * imageHeight / (board.cell_width || 240) * textScale));
    const font = `${kind === "row_label" ? 600 : 400} ${size}px ${BOARD_FONTS[style.font_family].family}`;
    measurement.font = font;
    return { ...style, size, font, lineHeight: Math.ceil(size * 1.4), padding,
      lines: (includeText || kind === "text") && String(value).trim() ? wrappedText(measurement, value, Math.max(1, width - padding * 2)) : [] };
  }
  const contentWidth = columns * cellWidth + (columns - 1) * gap;
  let totalHeight = padding;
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
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(totalWidth * scale));
  canvas.height = Math.max(1, Math.round(totalHeight * scale));
  const context = canvas.getContext("2d");
  if (!context) throw new Error("浏览器无法创建导出图像");
  context.fillStyle = "white"; context.fillRect(0, 0, canvas.width, canvas.height);
  context.scale(scale, scale);
  context.imageSmoothingEnabled = true; context.imageSmoothingQuality = "high";
  context.textBaseline = "top";
  function drawText(text, x, y, width, color) {
    context.font = text.font; context.textAlign = text.align; context.fillStyle = color;
    const anchor = text.align === "center" ? x + width / 2 : text.align === "right" ? x + width - text.padding : x + text.padding;
    text.lines.forEach((line, index) => context.fillText(line, anchor, y + index * text.lineHeight));
  }
  const textSlots = [];
  for (const row of visible) {
    if (!isCurrent()) throw new DOMException("导出预览已更新", "AbortError");
    const images = await Promise.all(row.entries.map(entry => entry.kind === "image" ? loadImage(entry) : null));
    let x = padding;
    const y = row.top + row.labelHeight;
    if (row.labelHeight) {
      const left = x + row.labelX, top = row.top + row.labelOffset;
      const inset = Math.max(2, (row.labelBoxHeight - row.labelText.lines.length * row.labelText.lineHeight) / 2);
      context.save();
      context.beginPath(); context.rect(left, top, row.labelWidth, row.labelBoxHeight); context.clip();
      drawText(row.labelText, left, top + inset, row.labelWidth, "#17231d");
      context.restore();
    }
    for (const [index, entry] of row.entries.entries()) {
      const width = cellWidth;
      const image = images[index];
      if (image) {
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
      else if (entry.kind === "text") {
        const text = typography(entry, "text", entry.text, width, 16);
        context.save(); context.beginPath(); context.rect(x, y, width, row.height); context.clip();
        drawText(text, x, y + Math.max(16, (row.height - text.lines.length * text.lineHeight) / 2), width, "#24362b");
        context.restore();
      }
      if (entry.kind === "empty" || entry.kind === "text") {
        const text = typography(entry, "text", entry.text, width, 16);
        textSlots.push({ id: entry.id, value: entry.text || "", x: x * scale, y: y * scale,
          width: width * scale, height: row.height * scale, fontSize: text.size * scale,
          align: entry.kind === "empty" ? "center" : text.align, fontFamily: BOARD_FONTS[text.font_family].family });
      }
      if (row.captionHeight) {
        drawText(entry.captionText, x, y + row.height + 8, width, "#34443b");
      }
      x += width + gap;
    }
  }
  const blob = await new Promise(resolve => canvas.toBlob(resolve, mimeType, quality));
  if (!blob) throw new Error("导出失败，请减小图片高度后重试");
  return { blob, width: canvas.width, height: canvas.height, textSlots,
    cellWidth: Math.round(cellWidth * scale), cellHeight: Math.round(imageHeight * scale), fontSize: Math.round(fontSize * scale) };
}

export function mountBoardExport(getLayout, updateTextCell) {
  const $ = selector => document.querySelector(selector);
  document.body.insertAdjacentHTML("beforeend", exportDialog);
  const dialog = $("#boardExportDialog");
  const editors = $("#boardExportTextEditors");
  let previewUrl = null, snapshot = null, sequence = 0, textTimer, extension = "png";
  function renderTextEditors(result) {
    if (!updateTextCell) return;
    const ids = new Set(result.textSlots.map(slot => slot.id));
    for (const editor of [...editors.children]) if (!ids.has(editor.dataset.cellId)) editor.remove();
    for (const slot of result.textSlots) {
      let editor = [...editors.children].find(element => element.dataset.cellId === slot.id);
      if (!editor) {
        editor = document.createElement("div"); editor.className = "export-text-slot"; editor.dataset.cellId = slot.id;
        const input = document.createElement("textarea"); input.maxLength = 10000; input.rows = 1;
        input.setAttribute("aria-label", "导出格子文字");
        editor.onclick = event => { if (event.target === editor) input.focus(); };
        input.oninput = () => {
          updateTextCell(slot.id, input.value);
          snapshot = structuredClone(getLayout());
          sequence++; $("#downloadBoardBtn").disabled = true;
          clearTimeout(textTimer); textTimer = setTimeout(preview, 250);
        };
        editor.append(input); editors.append(editor);
      }
      Object.assign(editor.style, { left: `${slot.x / result.width * 100}%`, top: `${slot.y / result.height * 100}%`,
        width: `${slot.width / result.width * 100}%`, height: `${slot.height / result.height * 100}%` });
      const input = editor.firstElementChild;
      if (document.activeElement !== input) input.value = slot.value;
      const previewWidth = $("#boardExportPreview").getBoundingClientRect().width;
      Object.assign(input.style, { fontSize: `${slot.fontSize * previewWidth / result.width}px`,
        textAlign: slot.align, fontFamily: slot.fontFamily });
      input.style.height = "0px"; input.style.height = `${input.scrollHeight}px`;
    }
  }
  async function preview() {
    if (!snapshot) return;
    clearTimeout(textTimer);
    const current = ++sequence;
    $("#downloadBoardBtn").disabled = true;
    $("#boardExportStatus").textContent = "正在拼接原始图片…";
    $("#boardExportSize").textContent = "";
    try {
      const quality = $("#exportQuality").value;
      const result = await composeBoardImage(snapshot, {
        imageHeight: Number($("#exportImageHeight").value), gap: Number($("#exportGap").value), includeText: $("#exportIncludeText").checked,
        aspectRatio: Number($("#exportAspectRatio").value), fit: $("#exportFit").value,
        textScale: Number($("#exportTextScale").value),
        mimeType: quality === "png" ? "image/png" : "image/jpeg",
        quality: quality === "png" ? undefined : Number(quality),
        isCurrent: () => current === sequence && dialog.open,
      });
      if (current !== sequence || !dialog.open) return;
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      previewUrl = URL.createObjectURL(result.blob);
      $("#boardExportPreview").src = previewUrl;
      await $("#boardExportPreview").decode();
      if (current !== sequence || !dialog.open) return;
      renderTextEditors(result);
      const format = result.blob.type === "image/jpeg" ? "JPEG" : "PNG";
      extension = format === "JPEG" ? "jpg" : "png";
      $("#boardExportStatus").textContent = `${result.width} × ${result.height} 像素 · 单图 ${result.cellWidth} × ${result.cellHeight} · ${format}`;
      const mb = result.blob.size / 1_000_000;
      $("#boardExportSize").textContent = mb < 0.01 ? "< 0.01 MB" : `${mb.toFixed(2)} MB`;
      $("#downloadBoardBtn").textContent = `下载 ${format}`;
      $("#downloadBoardBtn").disabled = false;
    } catch (error) { if (current === sequence) $("#boardExportStatus").textContent = error.message; }
  }
  $("#exportBoardBtn").onclick = async () => {
    const current = ++sequence;
    snapshot = null;
    $("#boardExportStatus").textContent = "正在整理画布…";
    $("#boardExportSize").textContent = "";
    $("#downloadBoardBtn").disabled = true;
    dialog.showModal();
    try {
      const layout = await getLayout();
      if (current !== sequence || !dialog.open) return;
      snapshot = structuredClone(layout);
      await preview();
    } catch (error) {
      if (current === sequence && dialog.open) $("#boardExportStatus").textContent = error.message;
    }
  };
  for (const id of ["exportQuality", "exportImageHeight", "exportGap", "exportIncludeText", "exportAspectRatio", "exportFit", "exportTextScale"]) $("#" + id).onchange = preview;
  $("#closeBoardExportBtn").onclick = () => dialog.close();
  dialog.addEventListener("close", () => {
    sequence++; clearTimeout(textTimer); editors.replaceChildren();
    $("#boardExportPreview").removeAttribute("src");
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = null; snapshot = null;
  });
  $("#downloadBoardBtn").onclick = () => {
    if (!previewUrl) return;
    const link = document.createElement("a");
    link.href = previewUrl; link.download = `${snapshot.title.replace(/[\\/:*?"<>|]/g, "_") || "画布"}.${extension}`;
    document.body.append(link); link.click(); link.remove();
  };
}
