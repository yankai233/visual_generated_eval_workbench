const clone = value => JSON.parse(JSON.stringify(value));
const clamp = (value, min, max) => Math.max(min, Math.min(max, value));
const DEFAULT = { u: 0.2, v: 0.35, z_rel: 0.66, intensity: 1, color: [1, 1, 1] };
const hex = color => "#" + color.map(c => Math.round(c * 255).toString(16).padStart(2, "0")).join("");
const rgb = value => [1, 3, 5].map(i => parseInt(value.slice(i, i + 2), 16) / 255);

export function mountLiveLightControls(root, { initial, changed }) {
  const stylesheet = document.createElement("link");
  stylesheet.rel = "stylesheet"; stylesheet.href = "/static/livelight-controls.css?v=8";
  root.append(stylesheet);
  const card = document.createElement("section");
  card.id = "liveLightControls"; card.className = "livelight-controls"; card.hidden = true;
  card.innerHTML = `<div class="livelight-card-heading"><strong>LiveLight 光源</strong><button type="button" id="editLiveLight" class="secondary-button">编辑光照 ↗</button></div>
    <output id="liveLightSummary" class="livelight-summary">
      ${["u", "v", "z_rel", "intensity"].map((key, i) => `<span class="livelight-summary-item"><b>${["X", "Y", "Z", "亮度"][i]}</b> <span data-light-summary="${key}"></span></span>`).join("")}
      <span class="livelight-summary-item livelight-summary-color"><span id="liveLightSwatch"></span><span data-light-summary="color"></span></span>
    </output>`;
  root.querySelector("#imageUploadField").before(card);
  const dialog = document.createElement("dialog");
  dialog.id = "liveLightDialog"; dialog.className = "livelight-dialog";
  dialog.setAttribute("aria-labelledby", "liveLightTitle");
  const axis = (key, title, min, max, value) => `<label class="livelight-field" for="liveLight-${key}"><span class="livelight-field-label">${["u", "v", "z_rel"].includes(key) ? `<b class="livelight-axis-badge" data-axis="${key}">${{u: "X", v: "Y", z_rel: "Z"}[key]}</b><span>${title.slice(2)}</span>` : title}</span><div>
    <input id="liveLight-${key}-range" data-light-range="${key}" type="range" min="${min}" max="${max}" step="0.01" value="${value}" aria-label="${title}滑条" />
    <input id="liveLight-${key}" data-light-number="${key}" type="number" min="${min}" ${key === "u" || key === "v" ? 'max="1"' : ""} step="0.01" value="${value}" aria-label="${title}" /></div></label>`;
  dialog.innerHTML = `<header><div><h2 id="liveLightTitle"><span class="livelight-brand">LiveLight</span><span class="livelight-title-divider" aria-hidden="true"></span>光照编辑</h2></div><button id="liveLightCancel" type="button" class="icon-button" aria-label="关闭光照编辑器">×</button></header>
    <div class="livelight-editor-body">
      <section class="livelight-preview-panel"><div id="liveLightScene" class="livelight-scene">
        <div id="liveLightPlane" class="livelight-plane">
          <img id="liveLightImage" alt="用于定位光源的原图" draggable="false" hidden />
          <div id="liveLightEmpty" class="livelight-empty" aria-label="尚未上传原图"></div>
          <div class="livelight-crosshair" aria-hidden="true"></div>
          <svg id="liveLightDragGuide" class="livelight-drag-guide" aria-hidden="true"><circle /><path /></svg>
          <div id="liveLightGizmo" class="livelight-gizmo">
          <span class="livelight-light-halo" aria-hidden="true"></span>
          <svg id="liveLightAxes" class="livelight-axes" viewBox="-100 -100 200 200" aria-label="光源移动轴">
            ${["u", "v", "z_rel"].map((key, i) => `<g data-light-axis="${key}" tabindex="0" role="slider" aria-label="${["X 左右", "Y 上下", "Z 远近"][i]}移动轴" aria-valuemin="${key === "z_rel" ? 0.01 : 0}" ${key !== "z_rel" ? 'aria-valuemax="1"' : ""}>
              <path class="livelight-axis-hit" /><path class="livelight-axis-line" /><path class="livelight-axis-arrow" /><text class="livelight-axis-label" text-anchor="middle" dominant-baseline="central"></text>
            </g>`).join("")}
          </svg>
          <button id="liveLightMarker" class="livelight-marker" type="button" aria-label="光源位置：拖动或用方向键移动，PageUp/PageDown调整深度">
            <svg class="livelight-bulb" viewBox="0 0 48 56" aria-hidden="true">
              <path class="livelight-bulb-glass" d="M24 3C13 3 7 11 7 20c0 7 4 11 8 15 2 2 2 5 2 7h14c0-2 0-5 2-7 4-4 8-8 8-15C41 11 35 3 24 3Z" />
              <path class="livelight-bulb-shine" d="M15 20c0-6 3-9 7-10" />
              <path class="livelight-bulb-filament" d="m19 29 5 5 5-5m-5 5v8" />
              <path class="livelight-bulb-base" d="M17 42h14v8l-4 4h-6l-4-4Z" /><path class="livelight-bulb-ridges" d="M17 45h14m-14 4h14" />
            </svg>
          </button>
          </div>
        </div><output id="liveLightDragTip" class="livelight-drag-tip" hidden></output></div>
        <div class="livelight-feedback">
          <div class="livelight-readouts">${["u", "v", "z_rel", "intensity"].map((key, i) => `<output data-light-readout="${key}"><b>${["X", "Y", "Z", "亮度"][i]}</b><span></span></output>`).join("")}</div>
          <output id="liveLightDragStatus" class="livelight-drag-status" aria-live="polite"></output>
        </div>
      </section>
      <section class="livelight-settings">
        <div class="livelight-presets" role="group" aria-label="光源位置预设"><button type="button" data-light-position="left">左侧</button><button type="button" data-light-position="right">右侧</button><button type="button" data-light-position="top">上方</button><button type="button" data-light-position="bottom">下方</button></div>
        ${axis("u", "X 左右", 0, 1, DEFAULT.u)}
        ${axis("v", "Y 上下", 0, 1, DEFAULT.v)}
        ${axis("z_rel", "Z 相对深度", 0.01, 2, DEFAULT.z_rel)}

        <label class="livelight-field" for="liveLightColor"><span>光源颜色</span><div class="livelight-color-row"><input id="liveLightColor" type="color" value="#ffffff" aria-label="光源颜色" /><input id="liveLightHex" type="text" value="#ffffff" maxlength="7" spellcheck="false" aria-label="光源颜色十六进制" /></div></label>
        <div class="livelight-presets" role="group" aria-label="光源颜色预设"><button type="button" data-light-color="white">白光</button><button type="button" data-light-color="warm">暖橙</button><button type="button" data-light-color="cool">冷蓝</button></div>
        ${axis("intensity", "亮度", 0, 3, 1)}

      </section>
    </div>
    <p id="liveLightError" class="inline-error" role="alert"></p>
    <footer><button id="resetLiveLight" type="button" class="secondary-button">恢复配置值</button><div><button id="discardLiveLight" type="button" class="secondary-button">取消</button><button id="applyLiveLight" type="button" class="primary-button compact">应用光照</button></div></footer>`;
  root.append(dialog);
  const $ = selector => root.querySelector(selector);
  const plane = $("#liveLightPlane"), scene = $("#liveLightScene"), marker = $("#liveLightMarker"), axes = $("#liveLightAxes");
  const axisVectors = {};
  const gizmo = $("#liveLightGizmo"), guide = $("#liveLightDragGuide");
  const depthScale = z => 0.55 + 0.9 / (1 + z / 0.66);
  const axisName = key => ({ u: "X", v: "Y", z_rel: "Z" })[key] || "X / Y";
  let light = clone(initial?.light || DEFAULT), defaults = clone(DEFAULT), draft = null;
  let configKey = initial?.configKey || null, sourceUrl = null, aspect = 1;
  let disabled = false, disposed = false, pointer = null, hoveredAxis = null, lastAdjustment = "", formKey = null;

  function current() { return draft || light; }
  function draw() {
    const value = current();
    gizmo.style.left = `${value.u * 100}%`; gizmo.style.top = `${value.v * 100}%`;
    // One transform for the bulb AND axes; all shafts meet at their common origin.
    gizmo.style.setProperty("--gizmo-scale", String(depthScale(value.z_rel)));
    drawAxes(value);
    drawFeedback(value);
    drawIntensity(value);
    marker.title = `X ${value.u.toFixed(3)}  Y ${value.v.toFixed(3)}  Z ${value.z_rel.toFixed(2)}`;
    $("#liveLightSwatch").style.background = hex(light.color);
    for (const item of card.querySelectorAll("[data-light-summary]")) {
      const key = item.dataset.lightSummary;
      item.textContent = key === "color" ? hex(light.color).toUpperCase() : light[key].toFixed(2);
    }
  }

  function drawIntensity(value) {
    // Saturating exposure cue: intensity changes light, never the bulb/axis geometry.
    const energy = value.intensity * Math.max(...value.color);
    const exposure = 1 - Math.exp(-energy);
    const warm = [255, 212, 59], off = [83, 96, 105];
    const glass = value.color.map((c, i) => Math.round(off[i] + (c * 255 * 0.55 + warm[i] * 0.45 - off[i]) * exposure));
    gizmo.style.setProperty("--light-color", hex(value.color));
    gizmo.style.setProperty("--bulb-fill", `rgb(${glass.join(",")})`);
    gizmo.style.setProperty("--bulb-shine", String(0.12 + 0.73 * exposure));
    gizmo.style.setProperty("--bulb-edge", energy > 0 ? "#fff3b0" : "#9baab2");
    gizmo.style.setProperty("--glow-opacity", String(0.8 * exposure));
    gizmo.style.setProperty("--glow-size", `${44 + 72 * Math.log1p(Math.min(energy, 100))}px`);
    gizmo.style.setProperty("--bulb-glow", `rgba(${value.color.map(c => Math.round(c * 255)).join(",")},${exposure})`);
    gizmo.style.setProperty("--bulb-glow-radius", `${4 + 12 * exposure}px`);
    gizmo.dataset.lightOn = String(energy > 0);
    $("#liveLight-intensity").setAttribute("aria-valuetext", value.intensity === 0 ? "0，光源熄灭" : `亮度 ${value.intensity.toFixed(2)}`);
  }

  function drawAxes(value) {
    const bounds = plane.getBoundingClientRect(), frame = scene.getBoundingClientRect();
    const cx = bounds.left + bounds.width * value.u, cy = bounds.top + bounds.height * value.v;
    // Turn handles inward near an edge so they remain reachable. X/Y labels show the sign.
    // Reserve space at the closest depth, so Z changes never flip axis directions.
    const reach = 103 * depthScale(0.01);
    const dx = frame.right - cx < reach ? -1 : 1, dy = frame.bottom - cy < reach ? -1 : 1;
    const zx = cx - frame.left < reach * Math.SQRT1_2 ? 1 : -1;
    const vectors = { u: [dx, 0], v: [0, dy], z_rel: [zx * Math.SQRT1_2, dy * Math.SQRT1_2] };
    for (const group of axes.querySelectorAll("[data-light-axis]")) {
      const key = group.dataset.lightAxis;
      const [x, y] = pointer ? pointer.vectors[key] : vectors[key];
      axisVectors[key] = [x, y];
      const path = `M ${x * 23} ${y * 23} L ${x * 72} ${y * 72}`;
      group.querySelector(".livelight-axis-hit").setAttribute("d", path);
      group.querySelector(".livelight-axis-line").setAttribute("d", `M 0 0 L ${x * 78} ${y * 78}`);
      group.querySelector(".livelight-axis-arrow").setAttribute("d", `M ${x * 69 - y * 3.5} ${y * 69 + x * 3.5} L ${x * 78} ${y * 78} L ${x * 69 + y * 3.5} ${y * 69 - x * 3.5}`);
      const label = group.querySelector("text");
      label.setAttribute("x", x * 89); label.setAttribute("y", y * 89);
      label.textContent = key === "u" ? (x > 0 ? "X" : "−X") : key === "v" ? (y > 0 ? "Y" : "−Y") : "Z";
      group.setAttribute("aria-valuenow", value[key]);
      group.setAttribute("aria-valuetext", key === "z_rel" ? `${value[key].toFixed(2)}，沿箭头移远` : value[key].toFixed(3));
      group.classList.toggle("dragging", pointer?.axis === key);
    }
  }

  function adjustment(value) {
    if (!pointer) return lastAdjustment;
    if (pointer.axis) {
      const delta = value[pointer.axis] - pointer.start[pointer.axis];
      const direction = pointer.axis === "z_rel" ? (delta > 0 ? "移远" : delta < 0 ? "移近" : "远近") : "变化";
      const boundary = pointer.axis === "z_rel" ? value.z_rel <= 0.01 : value[pointer.axis] === 0 || value[pointer.axis] === 1;
      return `${axisName(pointer.axis)}  ${direction} ${delta >= 0 ? "+" : ""}${delta.toFixed(3)}${boundary ? "  已到边界" : ""}`;
    }
    return `X / Y  ΔX ${(value.u - pointer.start.u).toFixed(3)}  ΔY ${(value.v - pointer.start.v).toFixed(3)}`;
  }

  function drawFeedback(value) {
    const active = pointer?.axis || (pointer ? "xy" : hoveredAxis || formKey);
    gizmo.classList.toggle("is-dragging", Boolean(pointer));
    gizmo.dataset.activeAxis = active || "";
    scene.classList.toggle("is-dragging", Boolean(pointer));
    for (const output of dialog.querySelectorAll("[data-light-readout]")) {
      const key = output.dataset.lightReadout;
      output.querySelector("span").textContent = value[key].toFixed(3) + (key === "intensity" && value.intensity === 0 ? "  熄灭" : "");
      const selected = active === key || (active === "xy" && ["u", "v"].includes(key));
      output.classList.toggle("active", selected);
      $(`#liveLight-${key}`).closest(".livelight-field").classList.toggle("is-active", selected);
    }
    $("#liveLightDragStatus").textContent = pointer ? `正在拖动 ${adjustment(value)}`
      : lastAdjustment ? `已调整 ${lastAdjustment}  ${hoveredAxis ? `可继续拖动 ${axisName(hoveredAxis)}` : "点击「应用光照」保存"}`
      : hoveredAxis ? `${axisName(hoveredAxis)}  ${hoveredAxis === "z_rel" ? "沿箭头移远，反向移近" : "按住轴拖动，仅改变该坐标"}`
      : "拖动轴限定方向；拖动灯泡自由移动";
    const tip = $("#liveLightDragTip");
    tip.hidden = !pointer; guide.style.display = pointer ? "block" : "none";
    if (!pointer) return;
    tip.textContent = `${pointer.axis ? `${axisName(pointer.axis)} ${value[pointer.axis].toFixed(3)}` : `X ${value.u.toFixed(3)}  Y ${value.v.toFixed(3)}`}\n${adjustment(value)}`;
    const frame = scene.getBoundingClientRect();
    tip.style.left = `${clamp(pointer.lastX - frame.left + 20, 8, Math.max(8, frame.width - 210))}px`;
    tip.style.top = `${clamp(pointer.lastY - frame.top + 22, 8, Math.max(8, frame.height - 68))}px`;
    const width = plane.clientWidth, height = plane.clientHeight;
    guide.setAttribute("viewBox", `0 0 ${width} ${height}`);
    const x = pointer.start.u * width, y = pointer.start.v * height;
    const circle = guide.querySelector("circle");
    circle.setAttribute("cx", x); circle.setAttribute("cy", y);
    circle.setAttribute("r", pointer.axis === "z_rel" ? 78 * depthScale(pointer.start.z_rel) : 8);
    guide.querySelector("path").setAttribute("d", `M ${x} ${y} L ${value.u * width} ${value.v * height}`);
  }

  function finishPointer(cancelled = false) {
    if (!pointer) return;
    const old = pointer;
    if (cancelled && draft) { draft = clone(old.start); lastAdjustment = ""; }
    else lastAdjustment = adjustment(current());
    pointer = null; hoveredAxis = null;
    if (plane.hasPointerCapture(old.id)) plane.releasePointerCapture(old.id);
    if (draft) syncForm(); else draw();
  }

  function fit() {
    if (!dialog.open) return;
    const width = Math.max(1, scene.clientWidth - 44), height = Math.max(1, scene.clientHeight - 44);
    const fitWidth = Math.min(width, height * aspect);
    plane.style.width = `${fitWidth}px`; plane.style.height = `${fitWidth / aspect}px`;
    draw();
  }

  function validate() {
    const errors = [];
    for (const input of dialog.querySelectorAll("[data-light-number]")) {
      const key = input.dataset.lightNumber, value = Number(input.value);
      const valid = input.value.trim() !== "" && Number.isFinite(value) &&
        (key === "z_rel" ? value > 0 : value >= 0) &&
        (!["u", "v"].includes(key) || value <= 1);
      input.setAttribute("aria-invalid", String(!valid));
      if (!valid) errors.push(`${key === "u" ? "X" : key === "v" ? "Y" : key === "z_rel" ? "Z" : "亮度"} 数值无效`);
    }
    if (!/^#[0-9a-f]{6}$/i.test($("#liveLightHex").value)) errors.push("颜色需使用 #RRGGBB 格式");
    $("#liveLightError").textContent = errors.join("；");
    $("#applyLiveLight").disabled = disabled || errors.length > 0;
    return errors.length === 0;
  }

  function syncForm(keys = ["u", "v", "z_rel", "intensity", "color"]) {
    const value = current();
    for (const key of keys) {
      if (key === "color") {
        $("#liveLightColor").value = hex(value.color); $("#liveLightHex").value = hex(value.color);
      } else {
        const number = $(`#liveLight-${key}`), range = $(`#liveLight-${key}-range`);
        number.value = String(value[key]);
        if (!["u", "v"].includes(key)) range.max = String(Math.max(key === "z_rel" ? 2 : 3, Math.ceil(value[key])));
        range.value = String(value[key]);
      }
    }
    validate(); draw();
  }

  function cancel() { finishPointer(true); draft = null; hoveredAxis = null; lastAdjustment = ""; dialog.close(); draw(); }
  function open() {
    if (disabled || disposed) return;
    draft = clone(light); lastAdjustment = ""; hoveredAxis = null; dialog.showModal(); syncForm(); fit();
  }
  $("#editLiveLight").addEventListener("click", open);
  $("#liveLightCancel").addEventListener("click", cancel);
  $("#discardLiveLight").addEventListener("click", cancel);
  dialog.addEventListener("cancel", event => { event.preventDefault(); cancel(); });
  $("#resetLiveLight").addEventListener("click", () => { finishPointer(true); lastAdjustment = ""; draft = clone(defaults); syncForm(); });
  $("#applyLiveLight").addEventListener("click", () => {
    if (!draft || !validate()) return;
    for (const input of dialog.querySelectorAll("[data-light-number]")) draft[input.dataset.lightNumber] = Number(input.value);
    if ($("#liveLightHex").value.toLowerCase() !== hex(draft.color)) draft.color = rgb($("#liveLightHex").value);
    light = clone(draft); draft = null; dialog.close(); draw(); changed();
  });

  for (const input of dialog.querySelectorAll("[data-light-number], [data-light-range]")) {
    input.addEventListener("focus", () => { formKey = input.dataset.lightNumber || input.dataset.lightRange; draw(); });
    input.addEventListener("blur", () => { formKey = null; draw(); });
    input.addEventListener("input", () => {
      if (!draft || disabled) return;
      const key = input.dataset.lightNumber || input.dataset.lightRange;
      const value = Number(input.value);
      if (key === "intensity" && input.value.trim() !== "" && Number.isFinite(value) && value >= 0) {
        lastAdjustment = `亮度 ${value.toFixed(3)}${value === 0 ? "  光源熄灭" : ""}`;
      }
      if (input.dataset.lightRange) {
        draft[key] = value; syncForm([key]);
      } else {
        validate();
        if (input.getAttribute("aria-invalid") !== "true") {
          draft[key] = value;
          const range = $(`#liveLight-${key}-range`);
          if (!["u", "v"].includes(key)) range.max = String(Math.max(key === "z_rel" ? 2 : 3, Math.ceil(value)));
          range.value = String(value); draw();
        }
      }
    });
  }
  $("#liveLightColor").addEventListener("input", event => {
    if (!draft || disabled) return;
    draft.color = rgb(event.target.value); syncForm(["color"]);
  });
  $("#liveLightHex").addEventListener("input", event => {
    if (!draft || disabled) return;
    validate();
    if (!/^#[0-9a-f]{6}$/i.test(event.target.value)) return;
    draft.color = rgb(event.target.value); $("#liveLightColor").value = event.target.value.toLowerCase(); draw();
  });
  for (const button of dialog.querySelectorAll("[data-light-position]")) {
    button.addEventListener("click", () => {
      const positions = { left: [0.2, 0.5], right: [0.8, 0.5], top: [0.5, 0.2], bottom: [0.5, 0.8] };
      [draft.u, draft.v] = positions[button.dataset.lightPosition]; syncForm(["u", "v"]);
    });
  }
  for (const button of dialog.querySelectorAll("[data-light-color]")) {
    button.addEventListener("click", () => {
      draft.color = { white: [1, 1, 1], warm: [1, 0.7, 0.4], cool: [0.4, 0.7, 1] }[button.dataset.lightColor];
      syncForm(["color"]);
    });
  }
  function move(event) {
    if (!draft || disabled || !pointer) return;
    pointer.lastX = event.clientX; pointer.lastY = event.clientY;
    const dx = event.clientX - pointer.x, dy = event.clientY - pointer.y;
    const round = value => Math.round(value * 1000) / 1000;
    if (pointer.axis === "z_rel") {
      const delta = (dx * pointer.vector[0] + dy * pointer.vector[1]) / 120;
      draft.z_rel = round(Math.max(0.01, pointer.start.z_rel + delta));
      syncForm(["z_rel"]);
    } else {
      const keys = pointer.axis ? [pointer.axis] : ["u", "v"];
      for (const key of keys) {
        draft[key] = round(clamp(pointer.start[key] + (key === "u" ? dx / pointer.bounds.width : dy / pointer.bounds.height), 0, 1));
      }
      syncForm(keys);
    }
  }
  plane.addEventListener("pointerdown", event => {
    if (!draft || disabled || pointer || event.button !== 0) return;
    event.preventDefault();
    const axis = event.target.closest("[data-light-axis]")?.dataset.lightAxis;
    const bounds = plane.getBoundingClientRect();
    if (!axis && !event.target.closest("#liveLightMarker")) {
      draft.u = Math.round(clamp((event.clientX - bounds.left) / bounds.width, 0, 1) * 1000) / 1000;
      draft.v = Math.round(clamp((event.clientY - bounds.top) / bounds.height, 0, 1) * 1000) / 1000;
    }
    pointer = { id: event.pointerId, axis, vector: axisVectors[axis], vectors: clone(axisVectors), x: event.clientX, y: event.clientY, lastX: event.clientX, lastY: event.clientY, start: clone(draft), bounds };
    plane.setPointerCapture(event.pointerId); syncForm();
  });
  plane.addEventListener("pointermove", event => { if (pointer?.id === event.pointerId) move(event); });
  plane.addEventListener("pointerup", event => {
    if (pointer?.id !== event.pointerId) return;
    move(event); finishPointer();
  });
  for (const name of ["pointercancel", "lostpointercapture"]) {
    plane.addEventListener(name, () => { finishPointer(true); });
  }
  axes.addEventListener("pointerover", event => {
    if (pointer) return;
    hoveredAxis = event.target.closest("[data-light-axis]")?.dataset.lightAxis || null; draw();
  });
  axes.addEventListener("pointerleave", () => { if (!pointer) { hoveredAxis = null; draw(); } });
  const blur = () => finishPointer(true);
  window.addEventListener("blur", blur);
  axes.addEventListener("keydown", event => {
    const key = event.target.closest("[data-light-axis]")?.dataset.lightAxis;
    if (!draft || disabled || !key || !["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) return;
    event.preventDefault();
    const delta = (["ArrowLeft", "ArrowUp"].includes(event.key) ? -1 : 1) * (event.shiftKey ? 0.05 : 0.01);
    draft[key] = Math.round(clamp(draft[key] + delta, key === "z_rel" ? 0.01 : 0, key === "z_rel" ? Infinity : 1) * 1000) / 1000;
    syncForm([key]);
  });
  marker.addEventListener("keydown", event => {
    if (!draft || disabled) return;
    const step = event.shiftKey ? 0.05 : 0.01;
    const keys = { ArrowLeft: ["u", -step], ArrowRight: ["u", step], ArrowUp: ["v", -step], ArrowDown: ["v", step], PageUp: ["z_rel", -0.05], PageDown: ["z_rel", 0.05] };
    if (!keys[event.key]) return;
    event.preventDefault(); const [key, delta] = keys[event.key];
    draft[key] = Math.round(clamp(draft[key] + delta, key === "z_rel" ? 0.01 : 0, key === "z_rel" ? Infinity : 1) * 1000) / 1000;
    syncForm([key]);
  });
  const observer = new ResizeObserver(fit); observer.observe(scene);
  $("#liveLightImage").addEventListener("load", () => { if (!disposed) fit(); });
  draw();

  return {
    setContext({ visible, source, config, configName }) {
      card.hidden = !visible;
      if (!visible && dialog.open) cancel();
      if (configName) {
        const nextDefaults = { ...clone(DEFAULT), ...clone(config || {}) };
        const nextKey = `${configName}:${JSON.stringify(nextDefaults)}`;
        defaults = nextDefaults;
        if (configKey !== nextKey) {
          configKey = nextKey; light = clone(defaults);
          if (dialog.open) { draft = clone(light); syncForm(); }
          draw();
        }
      }
      if (sourceUrl !== (source?.url || null)) {
        sourceUrl = source?.url || null; aspect = source ? source.width / source.height : 1;
        $("#liveLightImage").hidden = !sourceUrl; $("#liveLightEmpty").hidden = Boolean(sourceUrl);
        if (sourceUrl) $("#liveLightImage").src = sourceUrl;
        else $("#liveLightImage").removeAttribute("src");
        fit();
      }
    },
    setDisabled(value) {
      disabled = value; $("#editLiveLight").disabled = value;
      if (value && dialog.open) cancel();
    },
    value: () => clone(light),
    snapshot: () => ({ light: clone(light), configKey }),
    dispose() { disposed = true; observer.disconnect(); window.removeEventListener("blur", blur); if (dialog.open) cancel(); },
  };
}
