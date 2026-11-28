const copy = (value) => JSON.parse(JSON.stringify(value));
const clamp = (value, min = 0, max = 1) => Math.max(min, Math.min(max, value));
const FONT_FAMILIES = { default: "sans-serif", sans: '"Canvas Sans", sans-serif', serif: '"Canvas Serif", serif', handwriting: '"Canvas Handwriting", "Canvas Sans", cursive', mono: '"Canvas Mono", "Canvas Sans", monospace' };
const annotationFont = a => FONT_FAMILIES[a.font_family || "default"];

export function mountCanvasEditor(root, { changed, loadSample, previewChanged }) {
  const $ = (selector) => root.querySelector(selector);
  const dialog = $("#canvasDialog"), canvas = $("#drawingCanvas"), ctx = canvas.getContext("2d");
  const surface = $("#canvasSurface"), handles = $("#canvasSelectionHandles"), input = $("#canvasInlineText");
  const stage = root.querySelector(".canvas-stage"), fontLoads = new Map();
  let source = null, image = null, annotations = [], draft = [], selected = new Set();
  let tool = "ellipse", gesture = null, undo = [], redo = [], textEdit = null;
  let disabled = false, disposed = false, preview = null, samples = [], loadingImage = 0, sourceReady = Promise.resolve();
  const minSide = () => Math.min(canvas.width, canvas.height);
  const screenScale = () => canvas.width / (canvas.getBoundingClientRect().width || canvas.width);
  const pointPixels = ([x, y]) => [x * (canvas.width - 1), y * (canvas.height - 1)];
  const normalized = ([x, y]) => [clamp(x / (canvas.width - 1)), clamp(y / (canvas.height - 1))];
  const shapePoints = (a) => a.points.map(pointPixels);
  const names = { ellipse: "圈选", rect: "框选", polygon: "自由圈选", arrow: "箭头", pen: "画笔", text: "文字" };

  function bounds(a) {
    const points = shapePoints(a), xs = points.map(p => p[0]), ys = points.map(p => p[1]);
    if (a.type === "text") {
      const size = a.font_size * minSide(); ctx.font = `${size}px ${annotationFont(a)}`;
      const lines = a.text.split("\n");
      return [xs[0], ys[0], xs[0] + Math.max(size * .4, ...lines.map(line => ctx.measureText(line).width)), ys[0] + lines.length * size * 1.2];
    }
    return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
  }

  function drawShape(a) {
    const p = shapePoints(a), line = Math.max(1, a.width * minSide());
    ctx.strokeStyle = a.color; ctx.fillStyle = a.color; ctx.lineWidth = line;
    ctx.lineJoin = "round"; ctx.lineCap = "round"; ctx.beginPath();
    if (a.type === "ellipse" || a.type === "rect") {
      const [x1, y1, x2, y2] = bounds(a);
      if (a.type === "ellipse") ctx.ellipse((x1 + x2) / 2, (y1 + y2) / 2, Math.max(.1, (x2 - x1) / 2), Math.max(.1, (y2 - y1) / 2), 0, 0, Math.PI * 2);
      else ctx.rect(x1, y1, x2 - x1, y2 - y1);
      ctx.stroke();
    } else if (a.type === "text") {
      const size = a.font_size * minSide(); ctx.font = `${size}px ${annotationFont(a)}`; ctx.textBaseline = "top";
      a.text.split("\n").forEach((text, index) => {
        ctx.lineWidth = Math.max(1, size / 18) * 2; ctx.strokeStyle = "#ffffff";
        const y = p[0][1] + index * size * 1.2;
        ctx.strokeText(text, p[0][0], y); ctx.fillText(text, p[0][0], y);
      });
    } else {
      ctx.moveTo(...p[0]); p.slice(1).forEach(point => ctx.lineTo(...point));
      if (a.type === "polygon") ctx.closePath();
      if (a.type === "arrow" && p.length > 1) {
        const [[x1, y1], [x2, y2]] = p, angle = Math.atan2(y2 - y1, x2 - x1);
        const length = Math.min(Math.hypot(x2 - x1, y2 - y1) * .3, Math.max(line * 4, minSide() * .018));
        for (const delta of [-.48, .48]) { ctx.moveTo(x2, y2); ctx.lineTo(x2 - length * Math.cos(angle + delta), y2 - length * Math.sin(angle + delta)); }
      }
      ctx.stroke();
    }
  }

  function renderHandles() {
    handles.replaceChildren();
    if (selected.size !== 1 || textEdit || gesture?.shape) return;
    const index = [...selected][0], a = draft[index]; if (!a) return;
    const [x1, y1, x2, y2] = bounds(a);
    const positions = a.type === "arrow" ? shapePoints(a).map((p, i) => [i ? "end" : "start", p]) : [
      ["nw", [x1, y1]], ["ne", [x2, y1]], ["se", [x2, y2]], ["sw", [x1, y2]],
      ...(a.type === "text" ? [] : [["n", [(x1 + x2) / 2, y1]], ["e", [x2, (y1 + y2) / 2]], ["s", [(x1 + x2) / 2, y2]], ["w", [x1, (y1 + y2) / 2]]]),
    ];
    const labels = { nw: "左上角", ne: "右上角", se: "右下角", sw: "左下角", n: "上边", e: "右边", s: "下边", w: "左边", start: "箭头起点", end: "箭头终点" };
    positions.forEach(([name, [x, y]]) => {
      const button = document.createElement("button"); button.type = "button"; button.className = "canvas-handle";
      button.dataset.canvasHandle = name; button.setAttribute("aria-label", `调整${labels[name]}`);
      button.style.left = `${x / (canvas.width - 1) * 100}%`; button.style.top = `${y / (canvas.height - 1) * 100}%`;
      button.style.cursor = ["start", "end"].includes(name) ? "move" : `${name}-resize`;
      handles.append(button);
    });
  }

  function draw() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    if (image) ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
    draft.forEach((a, i) => { if (textEdit?.index !== i) drawShape(a); });
    if (gesture?.shape) drawShape(gesture.shape);
    ctx.save(); ctx.strokeStyle = "#0891b2"; ctx.lineWidth = screenScale(); ctx.setLineDash([5 * screenScale(), 4 * screenScale()]);
    selected.forEach(index => {
      if (draft[index] && textEdit?.index !== index) {
        const [x1, y1, x2, y2] = bounds(draft[index]); ctx.strokeRect(x1, y1, x2 - x1, y2 - y1);
      }
    });
    if (gesture?.marquee) {
      const [x1, y1] = pointPixels(gesture.start), [x2, y2] = pointPixels(gesture.end);
      ctx.fillStyle = "#0891b218"; ctx.fillRect(x1, y1, x2 - x1, y2 - y1); ctx.strokeRect(x1, y1, x2 - x1, y2 - y1);
    }
    ctx.restore(); renderHandles();
    $("#canvasSelectionCount").textContent = `${draft.length} 个标注 · 已选 ${selected.size}`;
    $("#canvasUndo").disabled = !undo.length; $("#canvasRedo").disabled = !redo.length;
    $("#canvasDelete").disabled = !selected.size;
    const list = $("#canvasAnnotationList"); list.replaceChildren();
    draft.forEach((a, index) => {
      const button = document.createElement("button"); button.type = "button";
      button.className = selected.has(index) ? "selected" : "";
      button.textContent = `${index + 1}. ${names[a.type]}${a.text ? " · " + a.text.slice(0, 32) : ""}`;
      button.style.borderLeft = `4px solid ${a.color}`;
      button.onclick = (event) => { finishText(); if (!event.shiftKey) selected.clear(); selected.has(index) ? selected.delete(index) : selected.add(index); syncProperties(); draw(); };
      button.ondblclick = () => { if (a.type === "text") beginText(index); };
      list.append(button);
    });
  }

  function checkpoint(before = draft) { undo.push(copy(before)); if (undo.length > 60) undo.shift(); redo = []; }
  function loadFont(family = "default") {
    if (family === "default") return Promise.resolve();
    if (!fontLoads.has(family)) {
      const name = FONT_FAMILIES[family]?.split(",")[0];
      if (!name) return Promise.reject(new Error("不支持的字体"));
      fontLoads.set(family, Promise.all([document.fonts.load(`30px ${name}`),
        ...(["mono", "handwriting"].includes(family) ? [document.fonts.load('30px "Canvas Sans"')] : [])]).catch(error => { fontLoads.delete(family); throw error; }));
    }
    return fontLoads.get(family);
  }
  const ensureFonts = list => Promise.all([...new Set(list.filter(a => a.type === "text").map(a => a.font_family || "default"))].map(loadFont));
  function layoutCanvas() {
    if (!dialog.open || !image || !stage.clientWidth || !stage.clientHeight) return;
    const fit = Math.min(Math.max(1, stage.clientWidth - 16) / canvas.width, Math.max(1, stage.clientHeight - 16) / canvas.height);
    const zoom = $("#canvasZoom").value, scale = zoom === "actual" ? 1 : fit * Number(zoom);
    surface.style.width = `${Math.max(1, Math.floor(canvas.width * scale))}px`;
    surface.style.height = `${Math.max(1, Math.floor(canvas.height * scale))}px`;
  }
  function syncPalette() {
    root.querySelectorAll("[data-canvas-color]").forEach(button => button.setAttribute("aria-pressed", String(button.dataset.canvasColor === $("#canvasColor").value)));
  }
  function selectTool(value, clearSelection = true) {
    finishText(); cancelGesture(); tool = value;
    if (clearSelection) selected.clear();
    root.querySelectorAll("[data-canvas-tool]").forEach(button => { button.classList.toggle("active", button.dataset.canvasTool === tool); button.setAttribute("aria-pressed", String(button.dataset.canvasTool === tool)); });
    canvas.style.cursor = tool === "select" ? "default" : tool === "text" ? "text" : "crosshair"; draw();
  }
  function syncProperties() {
    if (selected.size !== 1) return;
    const a = draft[[...selected][0]]; if (!a) return;
    $("#canvasColor").value = a.color;
    syncPalette();
    const width = String(Math.round(a.width * 1000)), stroke = $("#canvasStroke");
    if (![...stroke.options].some(option => option.value === width)) stroke.add(new Option(width, width));
    stroke.value = width; $("#canvasFontSize").value = Math.round(a.font_size * 1000);
    $("#canvasFontFamily").value = a.font_family || "default";
  }
  function refreshPreview() {
    $("#canvasStatus").textContent = source ? `${annotations.length} 个标注 · 点击图片编辑` : "点击上传的图片可编辑画布";
    preview = null;
    if (image) {
      const previous = draft, previousSelected = selected, previousGesture = gesture, previousEdit = textEdit;
      draft = annotations; selected = new Set(); gesture = null; textEdit = null; draw();
      const small = document.createElement("canvas"); small.width = 640; small.height = Math.round(640 * canvas.height / canvas.width);
      small.getContext("2d").drawImage(canvas, 0, 0, small.width, small.height);
      if (annotations.length) preview = small.toDataURL("image/png");
      draft = previous; selected = previousSelected; gesture = previousGesture; textEdit = previousEdit;
      if (dialog.open) draw();
    }
    previewChanged?.();
  }
  function setSource(ref) {
    if (ref?.url === source?.url) return sourceReady;
    const request = ++loadingImage;
    discardText(); cancelGesture(); source = ref || null; image = null; annotations = []; draft = []; selected.clear(); preview = null;
    if (dialog.open) dialog.close();
    $("#canvasStatus").textContent = ref ? "图片载入中…" : "点击上传的图片可编辑画布";
    sourceReady = (async () => {
      if (ref) {
        try {
          const next = new Image(); next.src = ref.url; await next.decode();
          if (disposed || request !== loadingImage) return;
          image = next; canvas.width = next.naturalWidth; canvas.height = next.naturalHeight;
        } catch { if (request === loadingImage) $("#canvasStatus").textContent = "原图载入失败，请重新上传"; }
      }
      if (request === loadingImage && !disposed) { refreshPreview(); changed(); }
    })();
    return sourceReady;
  }
  function setDocument(document) {
    if (!document || !source || document.width !== source.width || document.height !== source.height) return;
    discardText(); cancelGesture(); annotations = copy(document.annotations || []); draft = copy(annotations); selected.clear();
    refreshPreview(); changed();
    const current = annotations;
    ensureFonts(annotations).then(() => { if (!disposed && annotations === current) { refreshPreview(); changed(); } }).catch(error => { $("#canvasError").textContent = `字体载入失败：${error.message}`; });
  }
  function documentValue() { return source ? { version: 1, width: source.width, height: source.height, annotations: copy(annotations) } : null; }
  async function open() {
    await sourceReady;
    if (disabled || !image || disposed) return;
    discardText(); draft = copy(annotations); selected.clear(); undo = []; redo = [];
    $("#canvasZoom").value = "1"; $("#canvasError").textContent = "";
    if (!dialog.open) dialog.showModal();
    stage.scrollTop = 0; stage.scrollLeft = 0; layoutCanvas(); selectTool("ellipse"); draw();
  }
  function pointer(event) {
    const rect = canvas.getBoundingClientRect();
    return [clamp((event.clientX - rect.left) / rect.width), clamp((event.clientY - rect.top) / rect.height)];
  }

  function sizeTextInput() {
    if (!textEdit) return;
    const a = textEdit.annotation, [x, y] = a.points[0], scale = canvas.getBoundingClientRect().width / canvas.width;
    const size = a.font_size * minSide() * scale;
    ctx.font = `${size}px ${annotationFont(a)}`;
    const lines = (input.value || "输入文字").split("\n");
    input.style.left = `${x * 100}%`; input.style.top = `${y * 100}%`;
    input.style.fontSize = `${size}px`; input.style.color = a.color; input.style.fontFamily = annotationFont(a);
    input.style.width = `${Math.min(Math.max(size * 5, ...lines.map(line => ctx.measureText(line).width + 12)), Math.max(40, surface.clientWidth * (1 - x)))}px`;
    input.style.height = `${Math.max(size * 1.2 + 6, lines.length * size * 1.2 + 6)}px`;
  }
  function beginText(index, point) {
    finishText();
    if (index === null && draft.length >= 200) { $("#canvasError").textContent = "最多支持 200 个标注"; return; }
    const a = index === null ? newShape("text", [point]) : copy(draft[index]);
    textEdit = { index, annotation: a };
    selected = index === null ? new Set() : new Set([index]);
    input.value = a.text; input.hidden = false; draw(); sizeTextInput(); input.focus();
    loadFont(a.font_family).then(() => { if (!disposed && textEdit?.annotation === a) { sizeTextInput(); draw(); } }).catch(error => { $("#canvasError").textContent = `字体载入失败：${error.message}`; });
    if (index !== null) input.select();
  }
  function discardText() { textEdit = null; input.hidden = true; input.value = ""; }
  function finishText(cancel = false) {
    if (!textEdit) return;
    const current = textEdit, a = copy(current.annotation); a.text = input.value;
    discardText();
    if (!cancel) {
      if (a.text.trim()) {
        if (current.index === null) { checkpoint(); draft.push(a); selected = new Set([draft.length - 1]); }
        else if (JSON.stringify(a) !== JSON.stringify(draft[current.index])) { checkpoint(); draft[current.index] = a; }
      } else if (current.index !== null) { checkpoint(); draft.splice(current.index, 1); selected.clear(); }
    }
    syncProperties(); draw();
  }
  input.addEventListener("input", sizeTextInput);
  input.addEventListener("blur", () => finishText());
  input.addEventListener("keydown", (event) => {
    if (event.isComposing || event.keyCode === 229) return;
    if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); finishText(true); canvas.focus(); }
    else if ((event.ctrlKey || event.metaKey) && event.key === "Enter") { event.preventDefault(); finishText(); canvas.focus(); }
  });
  input.addEventListener("contextmenu", event => { event.preventDefault(); finishText(); canvas.focus(); });

  function segmentDistance(p, a, b) {
    const dx = b[0] - a[0], dy = b[1] - a[1], length = dx * dx + dy * dy;
    const t = length ? clamp(((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length) : 0;
    return Math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy);
  }
  function hitShape(point, bodies = false, kind = null) {
    const p = pointPixels(point), tolerance = 7 * screenScale();
    for (let i = draft.length - 1; i >= 0; i--) {
      const a = draft[i], [x1, y1, x2, y2] = bounds(a);
      if (kind && a.type !== kind) continue;
      if (p[0] < x1 - tolerance || p[0] > x2 + tolerance || p[1] < y1 - tolerance || p[1] > y2 + tolerance) continue;
      if (bodies || a.type === "text" || selected.has(i)) return i;
      if (a.type === "rect" && Math.min(Math.abs(p[0] - x1), Math.abs(p[0] - x2), Math.abs(p[1] - y1), Math.abs(p[1] - y2)) <= tolerance) return i;
      if (a.type === "ellipse") {
        const rx = Math.max(.1, (x2 - x1) / 2), ry = Math.max(.1, (y2 - y1) / 2);
        if (Math.abs(Math.hypot((p[0] - (x1 + x2) / 2) / rx, (p[1] - (y1 + y2) / 2) / ry) - 1) * Math.min(rx, ry) <= tolerance) return i;
      }
      const points = shapePoints(a); if (a.type === "polygon") points.push(points[0]);
      if (["arrow", "pen", "polygon"].includes(a.type) && points.slice(1).some((end, j) => segmentDistance(p, points[j], end) <= tolerance)) return i;
    }
    return -1;
  }
  function newShape(kind, points) {
    return { type: kind, points, color: $("#canvasColor").value, width: Number($("#canvasStroke").value) / 1000,
      text: "", font_size: clamp(Number($("#canvasFontSize").value) / 1000, .01, .1),
      ...($("#canvasFontFamily").value !== "default" && kind === "text" ? { font_family: $("#canvasFontFamily").value } : {}) };
  }
  function constrained(start, point, shift, kind) {
    if (!shift) return point;
    let [x, y] = pointPixels(point), [sx, sy] = pointPixels(start), dx = x - sx, dy = y - sy;
    if (kind === "arrow") {
      const length = Math.hypot(dx, dy), angle = Math.round(Math.atan2(dy, dx) / (Math.PI / 4)) * Math.PI / 4;
      x = sx + length * Math.cos(angle); y = sy + length * Math.sin(angle);
    } else { const edge = Math.min(Math.max(Math.abs(dx), Math.abs(dy)), dx < 0 ? sx : canvas.width - 1 - sx, dy < 0 ? sy : canvas.height - 1 - sy); x = sx + Math.sign(dx || 1) * edge; y = sy + Math.sign(dy || 1) * edge; }
    return normalized([x, y]);
  }
  function validShape(a) {
    if (a.type === "text") return Boolean(a.text.trim());
    const p = a.points;
    if (["pen", "polygon"].includes(a.type)) return p.length >= (a.type === "polygon" ? 3 : 2);
    return Math.hypot(p[1][0] - p[0][0], p[1][1] - p[0][1]) >= .002 && (a.type === "arrow" || (Math.abs(p[1][0] - p[0][0]) >= .002 && Math.abs(p[1][1] - p[0][1]) >= .002));
  }
  function cancelGesture() {
    if (!gesture) return;
    if (gesture.before) draft = gesture.before;
    gesture = null;
  }

  surface.addEventListener("pointerdown", (event) => {
    if (event.target === input || event.button !== 0 || gesture) return;
    const wasEditingText = Boolean(textEdit);
    finishText();
    const point = pointer(event), handle = event.target.closest("[data-canvas-handle]");
    event.preventDefault(); canvas.focus(); surface.setPointerCapture(event.pointerId);
    if (handle && selected.size === 1) {
      gesture = { start: point, before: copy(draft), pointerId: event.pointerId, resizing: handle.dataset.canvasHandle, index: [...selected][0] }; return;
    }
    const selectMode = tool === "select" || event.ctrlKey || event.metaKey;
    const hit = hitShape(point, selectMode, selectMode ? null : tool);
    if (wasEditingText && hit < 0) { selected.clear(); draw(); return; }
    if (hit >= 0) {
      if (event.shiftKey) { selected.has(hit) ? selected.delete(hit) : selected.add(hit); syncProperties(); draw(); return; }
      if (!selectMode && tool === "text" && draft[hit].type === "text") { beginText(hit); return; }
      if (!selected.has(hit)) selected = new Set([hit]);
      syncProperties(); gesture = { start: point, before: copy(draft), pointerId: event.pointerId, moving: true }; draw(); return;
    }
    if (!event.shiftKey || !selectMode) selected.clear();
    if (selectMode) { gesture = { start: point, end: point, pointerId: event.pointerId, marquee: true, selected: new Set(selected) }; draw(); return; }
    if (tool === "text") { beginText(null, point); return; }
    const shape = newShape(tool, [point]);
    if (["ellipse", "rect", "arrow"].includes(tool)) shape.points.push(point);
    gesture = { start: point, shape, pointerId: event.pointerId }; draw();
  });

  function resizeShape(point, shift) {
    const { before, index, resizing: handle } = gesture, original = before[index];
    const a = copy(original); const [x, y] = pointPixels(point);
    if (a.type === "arrow") {
      const index = handle === "start" ? 0 : 1;
      a.points[index] = constrained(a.points[1 - index], point, shift, "arrow");
    } else {
      const box = bounds(original), [ox1, oy1, ox2, oy2] = box;
      let [x1, y1, x2, y2] = box;
      if (handle.includes("w")) x1 = Math.min(x, x2 - 4);
      if (handle.includes("e")) x2 = Math.max(x, x1 + 4);
      if (handle.includes("n")) y1 = Math.min(y, y2 - 4);
      if (handle.includes("s")) y2 = Math.max(y, y1 + 4);
      if (original.type === "text") {
        const anchor = [handle.includes("w") ? ox2 : ox1, handle.includes("n") ? oy2 : oy1];
        const base = [handle.includes("w") ? ox1 : ox2, handle.includes("n") ? oy1 : oy2];
        const vx = base[0] - anchor[0], vy = base[1] - anchor[1];
        const requested = ((x - anchor[0]) * vx + (y - anchor[1]) * vy) / Math.max(1, vx * vx + vy * vy);
        a.font_size = clamp(original.font_size * requested, .01, .1);
        const scale = a.font_size / original.font_size;
        a.points = [normalized([handle.includes("w") ? anchor[0] - (ox2 - ox1) * scale : ox1, handle.includes("n") ? anchor[1] - (oy2 - oy1) * scale : oy1])];
      } else {
        if (shift && handle.length === 2) {
          const ratio = (ox2 - ox1) / Math.max(1, oy2 - oy1), width = Math.min(x2 - x1, (y2 - y1) * ratio);
          if (handle.includes("w")) x1 = x2 - width; else x2 = x1 + width;
          if (handle.includes("n")) y1 = y2 - width / ratio; else y2 = y1 + width / ratio;
        }
        a.points = original.points.map(p => {
          const [px, py] = pointPixels(p);
          return normalized([x1 + (px - ox1) / Math.max(1, ox2 - ox1) * (x2 - x1), y1 + (py - oy1) / Math.max(1, oy2 - oy1) * (y2 - y1)]);
        });
      }
    }
    draft[index] = a;
  }
  surface.addEventListener("pointermove", (event) => {
    if (!gesture || gesture.pointerId !== event.pointerId) {
      const selectMode = tool === "select" || event.ctrlKey || event.metaKey;
      if (event.target === canvas && !textEdit) canvas.style.cursor = hitShape(pointer(event), selectMode, selectMode ? null : tool) >= 0 ? "move" : selectMode ? "default" : tool === "text" ? "text" : "crosshair";
      return;
    }
    const point = pointer(event);
    if (gesture.moving) {
      const points = [...selected].flatMap(i => gesture.before[i].points);
      const dx = clamp(point[0] - gesture.start[0], -Math.min(...points.map(p => p[0])), 1 - Math.max(...points.map(p => p[0])));
      const dy = clamp(point[1] - gesture.start[1], -Math.min(...points.map(p => p[1])), 1 - Math.max(...points.map(p => p[1])));
      selected.forEach(i => { draft[i].points = gesture.before[i].points.map(([x, y]) => [x + dx, y + dy]); });
    } else if (gesture.resizing) resizeShape(point, event.shiftKey);
    else if (gesture.marquee) gesture.end = point;
    else if (["pen", "polygon"].includes(gesture.shape.type)) {
      const points = gesture.shape.points;
      if (points.length < 2000 && Math.hypot(point[0] - points.at(-1)[0], point[1] - points.at(-1)[1]) > .001) points.push(point);
    } else gesture.shape.points[1] = constrained(gesture.start, point, event.shiftKey, gesture.shape.type);
    draw();
  });
  function finishGesture(event) {
    if (!gesture || gesture.pointerId !== event.pointerId) return;
    const current = gesture; gesture = null;
    if (event.type === "pointercancel") { if (current.before) draft = current.before; draw(); return; }
    if (current.before) {
      if (current.resizing && !validShape(draft[current.index])) draft = current.before;
      else if (JSON.stringify(draft) !== JSON.stringify(current.before)) checkpoint(current.before);
    } else if (current.marquee) {
      const start = pointPixels(current.start), end = pointPixels(current.end), x1 = Math.min(start[0], end[0]), x2 = Math.max(start[0], end[0]), y1 = Math.min(start[1], end[1]), y2 = Math.max(start[1], end[1]);
      selected = current.selected;
      draft.forEach((a, i) => { const [bx1, by1, bx2, by2] = bounds(a); if (bx1 >= x1 && bx2 <= x2 && by1 >= y1 && by2 <= y2) selected.add(i); });
    } else if (validShape(current.shape)) {
      if (draft.length >= 200) $("#canvasError").textContent = "最多支持 200 个标注";
      else { checkpoint(); draft.push(current.shape); selected = new Set([draft.length - 1]); }
    }
    syncProperties(); draw();
  }
  surface.addEventListener("pointerup", finishGesture); surface.addEventListener("pointercancel", finishGesture);
  surface.addEventListener("dblclick", (event) => {
    if (event.target !== canvas) return;
    const index = hitShape(pointer(event), true);
    if (index >= 0 && draft[index].type === "text") { event.preventDefault(); beginText(index); }
  });
  surface.addEventListener("contextmenu", (event) => { event.preventDefault(); finishText(); cancelGesture(); selected.clear(); draw(); });

  root.querySelectorAll("[data-canvas-tool]").forEach(button => button.onclick = () => selectTool(button.dataset.canvasTool));
  for (const id of ["canvasColor", "canvasStroke", "canvasFontSize", "canvasFontFamily"]) {
    $("#" + id).addEventListener("change", () => {
      const value = $("#" + id).value;
      finishText(); $("#" + id).value = value; syncPalette();
      const family = $("#canvasFontFamily").value;
      loadFont(family).then(() => { if (!disposed) { sizeTextInput(); draw(); } }).catch(error => { $("#canvasError").textContent = `字体载入失败：${error.message}`; });
      if (!selected.size) return;
      checkpoint(); selected.forEach(index => {
        const a = draft[index];
        if (id === "canvasColor") a.color = value;
        else if (id === "canvasStroke") a.width = clamp(Number(value) / 1000, .001, .03);
        else if (id === "canvasFontFamily" && a.type === "text") a.font_family = family;
        else if (a.type === "text") a.font_size = clamp(Number(value) / 1000, .01, .1);
      }); draw();
    });
  }
  root.querySelectorAll("[data-canvas-color]").forEach(button => { button.onclick = () => { $("#canvasColor").value = button.dataset.canvasColor; $("#canvasColor").dispatchEvent(new Event("change", { bubbles: true })); }; });
  $("#canvasSelectAll").onclick = () => { finishText(); selected = new Set(draft.map((_, i) => i)); selectTool("select", false); };
  function removeSelected() { finishText(); if (selected.size) { checkpoint(); draft = draft.filter((_, i) => !selected.has(i)); selected.clear(); draw(); } }
  $("#canvasDelete").onclick = removeSelected;
  $("#canvasUndo").onclick = () => { finishText(); cancelGesture(); if (undo.length) { redo.push(copy(draft)); draft = undo.pop(); selected.clear(); draw(); } };
  $("#canvasRedo").onclick = () => { finishText(); cancelGesture(); if (redo.length) { undo.push(copy(draft)); draft = redo.pop(); selected.clear(); draw(); } };
  $("#canvasClear").onclick = () => { finishText(); if (draft.length) { checkpoint(); draft = []; selected.clear(); draw(); } };
  $("#canvasZoom").onchange = () => { finishText(); stage.scrollTop = 0; stage.scrollLeft = 0; layoutCanvas(); draw(); };
  const resizeObserver = new ResizeObserver(() => { if (dialog.open) { layoutCanvas(); sizeTextInput(); draw(); } }); resizeObserver.observe(stage);
  dialog.addEventListener("keydown", event => {
    if (["INPUT", "TEXTAREA", "SELECT"].includes(event.target.tagName) || event.isComposing) return;
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "a") { event.preventDefault(); $("#canvasSelectAll").click(); }
    if (["Delete", "Backspace"].includes(event.key)) { event.preventDefault(); removeSelected(); }
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "z") { event.preventDefault(); $(event.shiftKey ? "#canvasRedo" : "#canvasUndo").click(); }
  });
  dialog.addEventListener("cancel", event => {
    if (textEdit) { event.preventDefault(); finishText(true); }
    else if (gesture || selected.size) { event.preventDefault(); cancelGesture(); selected.clear(); draw(); }
  });
  $("#canvasCancel").onclick = () => { discardText(); cancelGesture(); dialog.close(); };
  $("#canvasApply").onclick = async () => {
    finishText(); cancelGesture();
    if (!draft.some(a => a.type !== "text")) { $("#canvasError").textContent = "请至少圈选一个区域或绘制一条箭头"; return; }
    try { await ensureFonts(draft); } catch (error) { $("#canvasError").textContent = `字体载入失败：${error.message}`; return; }
    annotations = copy(draft); dialog.close(); refreshPreview(); changed();
  };
  $("#loadCanvasSampleBtn").onclick = async () => {
    const sample = samples.find(item => item.id === $("#canvasSampleSelect").value); if (!sample || disabled) return;
    $("#loadCanvasSampleBtn").disabled = true;
    try { discardText(); cancelGesture(); await loadSample(sample); await open(); }
    catch (error) { $("#canvasError").textContent = `载入失败：${error.message}`; }
    finally { $("#loadCanvasSampleBtn").disabled = disabled; }
  };
  $("#canvasExport").onclick = () => {
    finishText();
    const blob = new Blob([JSON.stringify({ ...documentValue(), annotations: draft }, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob), link = document.createElement("a"); link.href = url; link.download = "canvas-instruction.json"; link.click(); setTimeout(() => URL.revokeObjectURL(url), 5000);
  };
  $("#canvasImport").onchange = async event => {
    try {
      const file = event.target.files[0]; if (!file) return;
      if (file.size > 1024 * 1024) throw new Error("标注文件不能超过 1MB");
      const document = JSON.parse(await file.text());
      if (document.version !== 1 || document.width !== source.width || document.height !== source.height || !Array.isArray(document.annotations) || document.annotations.length > 200) throw new Error("标注格式或原图尺寸不匹配");
      for (const a of document.annotations) {
        if (!Object.hasOwn(FONT_FAMILIES, a.font_family || "default")) throw new Error("不支持的字体");
        if (!["ellipse", "rect", "arrow", "pen", "polygon", "text"].includes(a.type) || !/^#[0-9a-f]{6}$/i.test(a.color) || !Array.isArray(a.points) || !a.points.length || a.points.length > 2000 || a.points.some(p => !Array.isArray(p) || p.length !== 2 || p.some(v => typeof v !== "number" || !Number.isFinite(v) || v < 0 || v > 1)) || !Number.isFinite(a.width) || a.width < .001 || a.width > .03 || !Number.isFinite(a.font_size) || a.font_size < .01 || a.font_size > .1 || typeof a.text !== "string" || a.text.length > 500) throw new Error("标注内容无效");
        if ((["ellipse", "rect", "arrow"].includes(a.type) && a.points.length !== 2) || (a.type === "text" && a.points.length !== 1) || !validShape(a)) throw new Error("标注端点或形状不正确");
      }
      await ensureFonts(document.annotations);
      finishText(); cancelGesture(); checkpoint(); draft = copy(document.annotations); selected.clear(); draw(); $("#canvasError").textContent = "";
    } catch (error) { $("#canvasError").textContent = error.message; }
    event.target.value = "";
  };
  fetch("/api/benchmarks/canvas_multi_object_v1/samples?language=zh").then(async response => {
    if (!response.ok) throw new Error("样例不可用"); samples = (await response.json()).samples;
    if (disposed) return;
    const select = $("#canvasSampleSelect"); select.replaceChildren(new Option("选择内置样例…", ""));
    samples.forEach(sample => select.add(new Option(sample.extra?.title || sample.id, sample.id))); $("#canvasSampleLoader").hidden = false;
  }).catch(() => { /* Custom uploads remain usable without built-in cases. */ });
  selectTool("ellipse"); syncPalette();
  return {
    open, setSource, setDocument, value: documentValue, previewUrl: url => !url || url === source?.url ? preview : null,
    valid() { return Boolean(source && image && annotations.some(a => a.type !== "text") && Math.min(source.width, source.height) >= 64 && Math.max(source.width, source.height) <= 4096); },
    setDisabled(value) { disabled = value; $("#loadCanvasSampleBtn").disabled = value; if (value && dialog.open) { discardText(); cancelGesture(); dialog.close(); } },
    dispose() { disposed = true; loadingImage++; resizeObserver.disconnect(); discardText(); if (dialog.open) dialog.close(); },
  };
}
