import { bulbImageUrl, bulbStyle } from "./canvas-board-bulbs.js?v=3";
import { BOARD_FONTS, boardTextStyle } from "./canvas-board-typography.js?v=4";
import { LABEL_STEP, rowLabelBox } from "./canvas-board-label.js?v=2";
import { hasBoardMarkdown, loadBoardMarkdownStyles, renderBoardMarkdown } from "./canvas-board-markdown.js?v=2";

const escapeHtml = value => String(value ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;")
  .replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#39;");

function readDataUrl(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(blob);
  });
}

const imageKey = cell => JSON.stringify([cell.url, bulbStyle(cell)]);

async function embedImages(cells, signal) {
  const entries = [...new Map(cells.filter(cell => cell.kind === "image").map(cell => [imageKey(cell), cell]))];
  const images = new Map();
  for (let start = 0; start < entries.length; start += 12) {
    signal?.throwIfAborted();
    await Promise.all(entries.slice(start, start + 12).map(async ([key, cell]) => {
      const url = await bulbImageUrl(cell.url, bulbStyle(cell));
      const response = await fetch(url, { signal });
      if (!response.ok) throw new Error("有图片加载失败，请检查画布后重试");
      const image = await response.blob();
      images.set(key, await readDataUrl(image));
    }));
  }
  return images;
}

export function comparisonExportTable(board, includeColumnLabels) {
  const template = document.createElement("template");
  template.innerHTML = board.comparisonTable.markup;
  const table = template.content.querySelector("table");
  if (!includeColumnLabels) table.tHead?.remove();
  for (const button of table.querySelectorAll("button[data-full-image]")) {
    const wrapper = document.createElement("div");
    wrapper.className = button.className;
    wrapper.append(...button.childNodes);
    button.replaceWith(wrapper);
  }
  return table;
}

async function composeComparisonHtml(board, { includeColumnLabels, textScale }, signal) {
  const table = comparisonExportTable(board, includeColumnLabels);
  const targets = [...table.querySelectorAll("img[data-original-image]")];
  const cells = targets.map(img => ({ kind: "image", url: img.dataset.originalImage }));
  const [images, styles] = await Promise.all([
    embedImages(cells, signal),
    Promise.all(board.comparisonTable.styles.map(async url => {
      const response = await fetch(url, { signal });
      if (!response.ok) throw new Error("结果对比样式加载失败");
      return response.text();
    })),
  ]);
  signal?.throwIfAborted();
  targets.forEach((image, index) => {
    image.setAttribute("src", images.get(imageKey(cells[index])));
    image.removeAttribute("data-original-image");
  });
  const title = escapeHtml(board.title);
  const methodCount = Number(table.style.getPropertyValue("--method-count"));
  // Keep the online table's column proportions and density at the exported page's viewport.
  const rowWidth = Math.max(1, methodCount) + 220 / 280;
  const density = `
body { padding: 10px; }
.matrix-viewport { max-height: calc(100vh - 20px); padding: 0; margin: 0; }
.comparison-table {
  --method-width: clamp(160px, calc((100vw - 38px) / ${rowWidth}), 280px);
  --sample-width: calc(var(--method-width) * .785714);
  font-size: calc(var(--method-width) * ${16 / 280 * textScale});
}
.comparison-table th,.comparison-table td { padding: calc(var(--method-width) * .036); }
.comparison-table .sample-column strong { font-size: calc(var(--method-width) * ${13 / 280 * textScale}); }
.sample-prompt, .cell-details { font-size: calc(var(--method-width) * ${12 / 280 * textScale}); }
.sample-prompt { max-width: none; margin-block: calc(var(--method-width) * .036); }
.row-tags span { font-size: calc(var(--method-width) * ${10 / 280 * textScale}); }
.cell-details { margin-block-start: calc(var(--method-width) * .029); }
.cell-image-button, .reference-images img { border-radius: calc(var(--method-width) * .029); }
`;
  const head = `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'">
<title>${title}</title><style>${styles.join("\n")}\n${density}</style></head><body>
<main class="matrix-viewport panel" aria-label="${title}" tabindex="0"><table class="comparison-table" style="--method-count:${methodCount}">`;
  const headers = [...table.children].filter(element => element.tagName !== "TBODY").map(element => element.outerHTML);
  const rows = [...table.tBodies[0].rows].map(row => row.outerHTML);
  return new Blob([head, ...headers, "<tbody>", ...rows, "</tbody></table></main></body></html>"], { type: "text/html;charset=utf-8" });
}

export async function composeBoardHtml(board, { imageHeight, aspectRatio, gap, includeText, includeColumnLabels, fit, textScale }, signal) {
  if (board.comparisonTable) return composeComparisonHtml(board, { includeColumnLabels, textScale }, signal);
  const columns = Math.max(1, ...board.rows.map(row => row.cells.length));
  const cells = board.rows.flatMap(row => row.cells);
  const markdown = cells.some(cell => cell.kind === "text" && hasBoardMarkdown(cell.text));
  const [images, markdownStyles] = await Promise.all([
    embedImages(cells, signal),
    markdown ? loadBoardMarkdownStyles() : "",
  ]);
  signal?.throwIfAborted();
  const title = escapeHtml(board.title);
  function textStyle(item, kind) {
    const style = boardTextStyle(board, item, kind);
    return escapeHtml(`text-align:${style.align};font-size:${style.font_size * textScale}px;font-family:${BOARD_FONTS[style.font_family].family}`);
  }
  async function textMarkup(cell) {
    let text = cell.text || "";
    let content = `<div class="plain-text">${escapeHtml(text)}</div>`;
    if (hasBoardMarkdown(text)) {
      const block = document.createElement("div");
      block.className = "canvas-markdown";
      block.append((await renderBoardMarkdown(text)).cloneNode(true));
      text = block.textContent;
      content = block.outerHTML;
    }
    const style = textStyle(cell, "text");
    const lines = text.split(/\r?\n/).map(line => line.trim()).filter(Boolean);
    if (Array.from(text.trim()).length <= 120 && lines.length <= 4) return `<div style="${style}">${content}</div>`;
    const excerpt = Array.from(lines.slice(0, 4).join(" ").replace(/\s+/g, " ")).slice(0, 120).join("").trimEnd();
    return `<details class="text-details" style="${style}"><summary><span class="text-excerpt">${escapeHtml(excerpt)}…</span><span class="text-expand">展开全文</span><span class="text-collapse">收起全文</span></summary>${content}</details>`;
  }
  async function cellMarkup(cell, index) {
    let visual = "";
    if (cell.kind === "image") {
      const alt = cell.caption || board.column_labels?.[index] || "画布图片";
      visual = `<img src="${escapeHtml(images.get(imageKey(cell)))}" alt="${escapeHtml(alt)}" loading="lazy">`;
    } else if (cell.kind === "text") {
      visual = await textMarkup(cell);
    }
    const caption = includeText && cell.caption?.trim()
      ? `<figcaption style="${textStyle(cell, "caption")}">${escapeHtml(cell.caption)}</figcaption>` : "";
    return `<figure><div class="visual ${cell.kind === "text" ? "text-visual" : ""}">${visual}</div>${caption}</figure>`;
  }
  function rowHeading(row) {
    if (!includeText || !row.label?.trim()) return "";
    const box = rowLabelBox(row);
    return `<div class="grid row-heading" style="margin-top:${box.offset * LABEL_STEP}px"><h2 style="grid-column:${box.column + 1} / span ${box.columns};${textStyle(row, "row_label")}">${escapeHtml(row.label)}</h2></div>`;
  }
  const headers = includeColumnLabels && board.column_labels?.some(label => label.trim())
    ? `<div class="grid column-headings" style="${textStyle(null, "column_label")}">${board.column_labels.slice(0, columns)
      .map(label => `<div>${escapeHtml(label)}</div>`).join("")}</div>` : "";
  const rows = await Promise.all(board.rows.map(async row => {
    const content = await Promise.all(row.cells.map(cellMarkup));
    return [`<section>${rowHeading(row)}<div class="grid">`, ...content, "</div></section>"];
  }));
  signal?.throwIfAborted();
  const cellWidth = Math.round(imageHeight * aspectRatio);
  const sheetWidth = columns * cellWidth + (columns - 1) * gap;
  const minimumWidth = columns * Math.min(156, cellWidth) + (columns - 1) * gap;
  const head = `<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'">
<title>${title}</title><style>
* { box-sizing: border-box; }
body { margin: 0; padding: 16px; color: #24362b; background: #fff; font-family: sans-serif; }
main { width: clamp(${minimumWidth}px, calc(100vw - 32px), ${sheetWidth}px); margin: 0 auto; }
h1 { margin: 0 0 12px; font-size: 20px; }
.grid { display: grid; grid-template-columns: repeat(${columns}, minmax(0, 1fr)); gap: ${gap}px; }
.column-headings { align-items: center; font-weight: 600; }
.column-headings div, .row-heading h2, figcaption { overflow-wrap: anywhere; white-space: pre-wrap; padding: 6px; }
section, .column-headings { margin-bottom: ${gap}px; }
.row-heading h2, figure { margin: 0; min-width: 0; }
.visual { position: relative; aspect-ratio: ${cellWidth} / ${imageHeight}; }
.visual img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: ${fit === "cover" ? "cover" : "contain"}; }
.text-visual { display: grid; align-content: center; padding: 10px; overflow-wrap: anywhere; }
.plain-text { white-space: pre-wrap; line-height: 1.5; }
.text-details summary { cursor: pointer; list-style: none; }
.text-details summary::-webkit-details-marker { display: none; }
.text-excerpt { display: -webkit-box; -webkit-line-clamp: 4; -webkit-box-orient: vertical; overflow: hidden; line-height: 1.5; }
.text-expand, .text-collapse { display: block; margin-top: 4px; color: #246447; font-size: .85em; font-weight: 600; }
.text-details:not([open]) .text-collapse, .text-details[open] :is(.text-excerpt, .text-expand) { display: none; }
.text-details[open] summary { margin-bottom: .5em; }
${markdownStyles}
</style></head><body><main><h1>${title}</h1>${headers}`;
  return new Blob([head, ...rows.flat(), "</main></body></html>"], { type: "text/html;charset=utf-8" });
}
