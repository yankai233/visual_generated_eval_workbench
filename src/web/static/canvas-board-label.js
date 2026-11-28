export const LABEL_STEP = 32;
const clamp = (value, minimum, maximum) => Math.max(minimum, Math.min(maximum, value));

export function rowLabelBox(row) {
  const count = Math.max(1, row.cells.length);
  const box = row.label_box;
  const column = clamp(box?.column || 0, 0, count - 1);
  return { column, columns: clamp(box?.columns || count, 1, count - column),
    offset: box?.offset || 0, lines: box?.lines || 1 };
}

function boxCSS({ column, columns, offset, lines }) {
  return `--label-start:${column};--label-span:${columns};--label-offset:${offset * LABEL_STEP}px;--label-height:${lines * LABEL_STEP}px`;
}

export function rowLabelMarkup(row, index, style, visible) {
  return `<div class="row-heading" ${visible ? "" : "hidden"} style="${boxCSS(rowLabelBox(row))}">
    <div class="row-label-box">
      <textarea data-row-label="${row.id}" style="${style.css}" aria-label="第 ${index + 1} 行说明" maxlength="200" rows="1">${style.text}</textarea>
      <span class="row-label-grip" data-label-gesture="move" title="拖动行说明">⠿</span>
      ${["west", "east", "north", "south"].map(edge => `<span class="row-label-resize ${edge}" data-label-gesture="${edge}" title="调整行说明大小"></span>`).join("")}
    </div></div>`;
}

export function mountRowLabelGestures(root, getRow, commit) {
  let gesture;
  root.addEventListener("pointerdown", event => {
    const handle = event.target.closest("[data-label-gesture]");
    if (!handle || event.button !== 0 || gesture) return;
    const row = getRow(handle.closest("[data-row]").dataset.row);
    if (!row) return;
    event.preventDefault();
    handle.setPointerCapture(event.pointerId);
    const style = getComputedStyle(root);
    const step = parseFloat(style.getPropertyValue("--cell-width")) + parseFloat(style.getPropertyValue("--board-cell-gap"));
    const box = rowLabelBox(row);
    gesture = { row, handle, element: handle.closest(".row-heading"), box, preview: box,
      step, pointer: event.pointerId, x: event.clientX, y: event.clientY };
    gesture.element.classList.add("adjusting");
  });
  root.addEventListener("pointermove", event => {
    if (gesture?.pointer !== event.pointerId) return;
    const { box, row, step, handle } = gesture;
    const dx = Math.round((event.clientX - gesture.x) / step);
    const dy = Math.round((event.clientY - gesture.y) / LABEL_STEP);
    const count = Math.max(1, row.cells.length);
    const next = { ...box };
    switch (handle.dataset.labelGesture) {
      case "move":
        next.column = clamp(box.column + dx, 0, count - box.columns);
        next.offset = clamp(box.offset + dy, 0, 20);
        break;
      case "west":
        next.column = clamp(box.column + dx, 0, box.column + box.columns - 1);
        next.columns = box.column + box.columns - next.column;
        break;
      case "east":
        next.columns = clamp(box.columns + dx, 1, count - box.column);
        break;
      case "north":
        next.offset = clamp(box.offset + dy, Math.max(0, box.offset + box.lines - 20), Math.min(20, box.offset + box.lines - 1));
        next.lines = box.offset + box.lines - next.offset;
        break;
      case "south":
        next.lines = clamp(box.lines + dy, 1, 20);
        break;
    }
    gesture.preview = next;
    gesture.element.style.cssText = boxCSS(next);
  });
  function end(event) {
    if (gesture?.pointer !== event.pointerId) return;
    const { row, element, box, preview } = gesture;
    gesture = null;
    element.classList.remove("adjusting");
    if (event.type === "pointerup" && Object.keys(box).some(key => box[key] !== preview[key])) {
      commit(row.id, preview);
    } else {
      element.style.cssText = boxCSS(box);
    }
  }
  for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) root.addEventListener(type, end);
}
