const clipboardKey = "canvas-board-table-clipboard:v1";

export function canvasTableFits(rows) {
  return rows.length <= 60 && rows.every(row => row.cells.length <= 40)
    && rows.reduce((total, row) => total + row.cells.length, 0) <= 600;
}

export function copyCanvasTable(axis, rows, columnLabels = []) {
  if (!canvasTableFits(rows)) throw new Error("所选内容超过单张 Canvas 的容量，请缩小选择");
  try { localStorage.setItem(clipboardKey, JSON.stringify({ axis, rows, column_labels: columnLabels })); }
  catch { throw new Error("浏览器无法保存复制的内容"); }
}

export function readCanvasTable() {
  try {
    const value = JSON.parse(localStorage.getItem(clipboardKey));
    if (["row", "column"].includes(value?.axis) && Array.isArray(value.rows) && value.rows.length && canvasTableFits(value.rows)) {
      const columnLabels = Array.isArray(value.column_labels) ? value.column_labels.slice(0, 40) : [];
      return { ...value, column_labels: columnLabels.map(label => typeof label === "string" ? label.slice(0, 120) : "") };
    }
  } catch {}
  return null;
}

export function clearCanvasTable() {
  try { localStorage.removeItem(clipboardKey); } catch {}
}
