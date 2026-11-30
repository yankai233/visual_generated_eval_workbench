const directories = new Map();
const lookup = (items, key) => Object.hasOwn(items, key) ? items[key] : undefined;
const defaultId = path => path.length ? "default:" + JSON.stringify(path) : null;
const storageKey = "workbench.folder-organizer";
const organizerRow = "[data-organizer-entry], [data-organizer-folder] > summary";

const escapeHtml = value => String(value ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;")
  .replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#39;");

export function folderDirectory(scope) {
  if (directories.has(scope)) return directories.get(scope);
  let state = { folders: {}, entries: {} }, request = 0;
  let edits = Promise.resolve();
  const listeners = new Set();
  const endpoint = `/api/folder-organizer/${scope}`;
  function publish(directory) {
    state = directory;
    listeners.forEach(listener => listener());
  }
  async function refresh() {
    const current = ++request;
    try {
      const response = await fetch(endpoint, { cache: "no-store" });
      if (!response.ok) return;
      const directory = await response.json();
      if (current === request) publish(directory);
    } catch { /* Keep the current folder layout available. */ }
  }
  const directory = {
    get state() { return state; },
    refresh,
    subscribe(callback) { listeners.add(callback); return () => listeners.delete(callback); },
    edit(payload) {
      const pending = edits.then(async () => {
        const response = await fetch(endpoint, {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
        });
        const result = await response.json();
        if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "目录更新失败");
        request++;
        publish(result.directory);
        try { localStorage.setItem(storageKey, `${scope}:${Date.now()}`); } catch {}
        return result.target;
      });
      edits = pending.catch(() => {});
      return pending;
    },
  };
  directories.set(scope, directory);
  window.addEventListener("storage", event => {
    if (event.key === storageKey && event.newValue?.startsWith(scope + ":")) refresh();
  });
  refresh();
  return directory;
}

export function buildFolderTree(entries, directory, defaultPath = () => []) {
  const root = { key: null, children: new Map(), leaves: [], descendants: [] };
  const folders = new Map(), items = new Map();
  const trash = [];

  function addFolder(id) {
    if (id === null) return root;
    if (folders.has(id)) return folders.get(id);
    let metadata = lookup(directory.folders, id);
    if (!metadata) {
      const path = JSON.parse(id.slice("default:".length));
      metadata = { label: path.at(-1), parent: defaultId(path.slice(0, -1)) };
    }
    const parent = addFolder(metadata.parent);
    const node = { ...metadata, key: id, hidden: Boolean(metadata.deleted || parent.hidden),
      children: new Map(), leaves: [], descendants: [] };
    folders.set(id, node);
    if (!node.hidden) parent.children.set(id, node);
    return node;
  }

  for (const [index, entry] of entries.entries()) {
    const preference = lookup(directory.entries, entry.name) || {};
    const parent = Object.hasOwn(preference, "parent") ? preference.parent : defaultId(defaultPath(entry));
    const node = preference.deleted ? null : addFolder(parent);
    const hidden = !node || Boolean(node.hidden);
    items.set(entry.name, { label: preference.label || entry.label || entry.name, parent, hidden });
    if (hidden) continue;
    node.leaves.push(index);
    for (let folder = node; folder !== root; folder = addFolder(folder.parent)) folder.descendants.push(entry);
  }
  Object.keys(directory.folders).forEach(addFolder);
  for (const [id, folder] of folders) {
    if (folder.deleted) trash.push({ kind: "folder", id, label: folder.label });
  }
  for (const [id, entry] of Object.entries(directory.entries)) {
    if (entry.deleted) trash.push({ kind: "entry", id, label: items.get(id)?.label || entry.trash_label || id });
  }
  return { ...root, folders, items, trash };
}

export function renderFolderTree(tree, { renderEntry, openFolder, count }) {
  function render(node) {
    const folders = [...node.children.values()].map(folder => `<details class="benchmark-folder" data-organizer-folder="${escapeHtml(folder.key)}" ${openFolder(folder) ? "open" : ""}>
      <summary draggable="true"><span class="benchmark-folder-icon" aria-hidden="true"></span><strong>${escapeHtml(folder.label)}</strong><span class="benchmark-folder-count">${escapeHtml(count(folder))}</span></summary>
      <div class="benchmark-folder-content">${render(folder)}</div></details>`).join("");
    return folders + node.leaves.map(renderEntry).join("");
  }
  return render(tree);
}

let menu, dialog;

function organizerControls() {
  if (menu) return;
  document.body.insertAdjacentHTML("beforeend", `
    <div class="folder-action-menu" role="menu" aria-label="目录操作" hidden></div>
    <dialog class="yaml-dialog folder-edit-dialog" aria-labelledby="folderEditTitle">
      <form class="dialog-card"><div class="section-heading"><h2 id="folderEditTitle"></h2></div>
        <label class="field" data-folder-field="label"><span>名称</span><input maxlength="120" required /></label>
        <label class="field" data-folder-field="parent"><span>目标文件夹</span><select></select></label>
        <p data-folder-message hidden></p>
        <p class="inline-error" role="alert" hidden></p>
        <div class="dialog-actions"><button type="button" class="secondary-button" data-folder-cancel>取消</button><button type="submit" class="primary-button compact">确认</button></div>
      </form>
    </dialog>`);
  menu = document.querySelector(".folder-action-menu");
  dialog = document.querySelector(".folder-edit-dialog");
  dialog.querySelector("[data-folder-cancel]").onclick = () => dialog.close();
  document.addEventListener("pointerdown", event => {
    if (!event.composedPath().includes(menu)) menu.hidden = true;
  });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && !menu.hidden) menu.hidden = true;
  });
  window.addEventListener("resize", () => { menu.hidden = true; });
}

function folderOptions(tree, omitted) {
  const result = [[null, "根目录"]];
  function append(node, prefix) {
    for (const folder of node.children.values()) {
      if (omitted.has(folder.key)) continue;
      const label = prefix ? `${prefix} / ${folder.label}` : folder.label;
      result.push([folder.key, label]);
      append(folder, label);
    }
  }
  append(tree, "");
  return result;
}

function revealFolderPath(node) {
  for (let folder = node?.closest("[data-organizer-folder]"); folder; folder = folder.parentElement.closest("[data-organizer-folder]")) {
    folder.open = true;
  }
}

function validateFolderName(tree, id, parent, label) {
  const siblings = (parent === null ? tree : tree.folders.get(parent))?.children;
  if (siblings && [...siblings.values()].some(folder => folder.key !== id && folder.label === label)) {
    throw new Error("此位置已有同名文件夹");
  }
}

function revealDestination(root, parent) {
  const folder = [...root.querySelectorAll("[data-organizer-folder]")]
    .find(element => element.dataset.organizerFolder === parent);
  revealFolderPath(folder);
}

function moveItems(directory, tree, items, parent) {
  const labels = new Set();
  for (const { kind, id, label } of items) {
    if (kind !== "folder") continue;
    validateFolderName(tree, id, parent, label);
    if (labels.has(label)) throw new Error("所选项目中有同名文件夹");
    labels.add(label);
  }
  return directory.edit({ action: "move", items, parent });
}

function directoryItem(tree, kind, id) {
  return (kind === "entry" ? tree.items : tree.folders).get(id);
}

function hasAncestor(tree, parent, ids) {
  for (; parent != null; parent = tree.folders.get(parent)?.parent) {
    if (ids.has(parent)) return true;
  }
  return false;
}

function openFolderEdit({ action, kind, id, target, parent, items = [], directory, getTree, renameEntry, root, complete }) {
  const naming = action === "create" || action === "rename";
  const form = dialog.querySelector("form"), field = form.querySelector("input"), destination = form.querySelector("select");
  const error = form.querySelector('[role="alert"]'), submit = form.querySelector('[type="submit"]');
  const message = form.querySelector("[data-folder-message]");
  message.hidden = action !== "delete";
  message.textContent = `将 ${items.length} 项移到「已删除」？选中的文件夹及其中的内容会一起隐藏，可以恢复。`;
  dialog.querySelector("h2").textContent = { create: "新建文件夹", rename: "重命名", move: "移动到文件夹", delete: "删除" }[action];
  field.closest("label").hidden = !naming;
  field.disabled = !naming;
  field.value = action === "rename" ? target.label : "";
  destination.closest("label").hidden = action !== "move";
  destination.disabled = action !== "move";
  destination.replaceChildren(...folderOptions(getTree(), new Set(items.filter(item => item.kind === "folder").map(item => item.id)))
    .map(([value, label]) => new Option(label, value ?? "")));
  destination.value = parent ?? "";
  error.hidden = true;
  submit.disabled = false;
  form.onsubmit = async event => {
    event.preventDefault();
    const label = field.value.trim();
    const nextParent = action === "move" ? destination.value || null : parent;
    error.hidden = true;
    submit.disabled = true;
    try {
      if (naming) {
        if (!label) throw new Error("名称不能为空");
        if (kind === "folder") validateFolderName(getTree(), id, nextParent, label);
        if (action === "rename" && kind === "entry" && renameEntry) await renameEntry(id, label);
        else await directory.edit({ action, kind, id, parent: nextParent, label });
      } else if (action === "move") {
        const tree = getTree();
        const moving = items.filter(item => directoryItem(tree, item.kind, item.id)?.parent !== nextParent);
        if (moving.length) await moveItems(directory, tree, moving, nextParent);
      } else {
        await directory.edit({ action, items });
      }
      if (action !== "delete") revealDestination(root, nextParent);
      complete?.();
      dialog.close();
    } catch (failure) {
      error.textContent = failure.message;
      error.hidden = false;
    } finally { submit.disabled = false; }
  };
  dialog.showModal();
  if (naming) { field.focus(); field.select(); }
  else if (action === "move") destination.focus();
}

function mountFolderDrag(root, directory, getTree, dragItems, complete) {
  const rootDrop = document.createElement("div");
  rootDrop.className = "organizer-root-drop";
  rootDrop.textContent = "移到根目录";
  const error = document.createElement("div");
  error.className = "organizer-move-error";
  error.setAttribute("role", "alert");
  let drag, highlight, expandTimer;

  function setHighlight(element) {
    if (highlight === element) return;
    clearTimeout(expandTimer);
    highlight?.classList.remove("organizer-drop-target");
    highlight = element;
    highlight?.classList.add("organizer-drop-target");
    if (element?.matches("summary")) {
      expandTimer = setTimeout(() => { element.parentElement.open = true; }, 650);
    }
  }

  function finish() {
    setHighlight(null);
    rootDrop.remove();
    drag?.element.classList.remove("organizer-drag-source");
    drag = null;
  }

  function start(event) {
    const element = event.target.closest('[data-organizer-entry][draggable="true"], [data-organizer-folder] > summary');
    if (!element || !event.dataTransfer) return;
    const kind = element.hasAttribute("data-organizer-entry") ? "entry" : "folder";
    const id = kind === "entry" ? element.dataset.organizerEntry : element.parentElement.dataset.organizerFolder;
    const tree = getTree();
    const item = (kind === "entry" ? tree.items : tree.folders).get(id);
    if (!item) return;
    error.remove();
    finish();
    const items = dragItems(kind, id, item);
    drag = { element, items, folders: new Set(items.filter(item => item.kind === "folder").map(item => item.id)) };
    element.addEventListener("dragend", finish, { once: true });
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("application/x-workbench-folder-item", id);
    element.classList.add("organizer-drag-source");
    root.append(rootDrop);
  }

  function destination(event) {
    const element = event.target === rootDrop ? rootDrop : event.target.closest("[data-organizer-folder] > summary");
    if (!drag || !element) return null;
    const folder = element === rootDrop ? null : element.parentElement;
    const parent = folder?.dataset.organizerFolder ?? null;
    const tree = getTree();
    if (hasAncestor(tree, parent, drag.folders)) return null;
    const moving = drag.items.filter(item => directoryItem(tree, item.kind, item.id)?.parent !== parent);
    return moving.length ? { element, parent, moving } : null;
  }

  function over(event) {
    if (!drag) return;
    const target = destination(event);
    setHighlight(target?.element ?? null);
    if (!target) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
  }

  async function drop(event) {
    const target = destination(event);
    if (!target) return;
    event.preventDefault();
    const { parent, moving } = target;
    finish();
    try {
      await moveItems(directory, getTree(), moving, parent);
      revealDestination(root, parent);
      complete();
    } catch (failure) {
      error.textContent = failure.message;
      root.append(error);
    }
  }

  function leave(event) {
    if (!highlight?.contains(event.relatedTarget)) setHighlight(null);
  }

  const handlers = { dragstart: start, dragover: over, dragleave: leave, drop };
  for (const [type, handler] of Object.entries(handlers)) root.addEventListener(type, handler);
  return () => {
    finish();
    error.remove();
    for (const [type, handler] of Object.entries(handlers)) root.removeEventListener(type, handler);
  };
}

export function mountFolderContext(root, { directory, getTree, renameEntry, render, showCreate }) {
  const toolbar = document.createElement("div");
  toolbar.className = "organizer-toolbar";
  toolbar.innerHTML = `
    ${showCreate ? '<button type="button" class="text-button" data-organizer-create title="在根目录新建文件夹">新建文件夹</button>' : ""}
    <button type="button" class="text-button" data-organizer-mode="select" aria-pressed="false" title="按住 Ctrl 或 ⌘ 点击条目或文件夹可多选">多选</button>
    <button type="button" class="text-button" data-organizer-mode="trash" aria-pressed="false">已删除</button>
    <div class="organizer-batch" hidden>
      <span role="status"></span>
      <button type="button" class="text-button" data-organizer-action="move">移动到…</button>
      <button type="button" class="text-button organizer-delete" data-organizer-action="delete">删除</button>
    </div>`;
  const trash = document.createElement("div");
  trash.className = "organizer-trash";
  const selected = new Map();
  let mode = "";
  const key = (kind, id) => kind + ":" + id;
  const payload = (kind, id, item) => ({ kind, id, label: item.label.slice(0, 120) });
  const batch = toolbar.querySelector(".organizer-batch");

  function rowIdentity(row) {
    return row.hasAttribute("data-organizer-entry")
      ? { kind: "entry", id: row.dataset.organizerEntry }
      : { kind: "folder", id: row.parentElement.dataset.organizerFolder };
  }

  function togglePickedRow(row) {
    if (mode !== "select") return false;
    const container = row.matches("summary") ? row : row.parentElement;
    const checkbox = container.querySelector(":scope > .organizer-pick");
    if (!checkbox) return false;
    checkbox.click();
    return true;
  }

  function selection() {
    const tree = getTree();
    const items = [...selected.values()].filter(item => directoryItem(tree, item.kind, item.id)?.hidden === false);
    const folders = new Set(items.filter(item => item.kind === "folder").map(item => item.id));
    return items.filter(item => !hasAncestor(tree, directoryItem(tree, item.kind, item.id).parent, folders))
      .map(item => payload(item.kind, item.id, directoryItem(tree, item.kind, item.id)));
  }

  function updateToolbar() {
    const count = selection().length;
    batch.querySelector('[role="status"]').textContent = `已选 ${count} 项`;
    batch.querySelectorAll("button").forEach(button => { button.disabled = !count; });
  }

  function decorate() {
    toolbar.querySelectorAll("[data-organizer-mode]").forEach(button => {
      button.setAttribute("aria-pressed", String(button.dataset.organizerMode === mode));
    });
    batch.hidden = mode !== "select";
    root.classList.toggle("organizer-show-trash", mode === "trash");
    const create = toolbar.querySelector("[data-organizer-create]");
    if (create) create.hidden = mode === "trash";
    root.prepend(toolbar);
    if (mode === "trash") {
      trash.replaceChildren();
      const records = getTree().trash;
      if (!records.length) trash.textContent = "没有已删除的项目";
      for (const item of records) {
        const row = document.createElement("div");
        row.className = "organizer-trash-row";
        const label = document.createElement("span");
        label.textContent = item.label;
        const restore = document.createElement("button");
        restore.type = "button";
        restore.className = "text-button";
        restore.textContent = "恢复";
        restore.setAttribute("aria-label", `恢复 ${item.label}`);
        restore.onclick = async () => {
          restore.disabled = true;
          try {
            await directory.edit({ action: "restore", items: [{ kind: item.kind, id: item.id }] });
          } catch (failure) {
            restore.disabled = false;
            const error = document.createElement("p");
            error.setAttribute("role", "alert");
            error.textContent = failure.message;
            row.append(error);
          }
        };
        row.append(label, restore);
        trash.append(row);
      }
      root.append(trash);
    }
    if (mode !== "select") return;
    const tree = getTree();
    for (const row of root.querySelectorAll(organizerRow)) {
      const { kind, id } = rowIdentity(row);
      const item = directoryItem(tree, kind, id);
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.className = "organizer-pick";
      checkbox.setAttribute("aria-label", `选中 ${item.label}`);
      checkbox.checked = selected.has(key(kind, id));
      checkbox.addEventListener("click", event => event.stopPropagation());
      checkbox.onchange = () => {
        if (checkbox.checked) selected.set(key(kind, id), { kind, id });
        else selected.delete(key(kind, id));
        updateToolbar();
      };
      if (kind === "folder") row.append(checkbox);
      else {
        const wrapper = document.createElement("div");
        wrapper.className = "organizer-selectable";
        row.before(wrapper);
        wrapper.append(checkbox, row);
      }
    }
    updateToolbar();
  }

  function clearSelection() {
    if (!selected.size) return;
    selected.clear();
    root.querySelectorAll(".organizer-pick:checked").forEach(checkbox => { checkbox.checked = false; });
    updateToolbar();
  }

  toolbar.onclick = event => {
    const button = event.target.closest("button");
    if (!button) return;
    if (button.dataset.organizerMode) {
      clearSelection();
      mode = mode === button.dataset.organizerMode ? "" : button.dataset.organizerMode;
      render();
    } else if (button.hasAttribute("data-organizer-create")) {
      organizerControls();
      openFolderEdit({ action: "create", kind: "folder", id: "", parent: null, directory, getTree, root });
    } else if (button.dataset.organizerAction) {
      organizerControls();
      openFolderEdit({ action: button.dataset.organizerAction, items: selection(),
        directory, getTree, root, complete: clearSelection });
    }
  };
  const disposeDrag = mountFolderDrag(root, directory, getTree, (kind, id, item) =>
    mode === "select" && selected.has(key(kind, id)) ? selection() : [payload(kind, id, item)], clearSelection);

  function modifierSelect(event) {
    if ((!event.ctrlKey && !event.metaKey) || mode === "trash") return;
    const row = event.target.closest(organizerRow);
    const control = event.target.closest("button, input, select, textarea, a");
    if (!row || (control && control !== row)) return;
    event.preventDefault();
    event.stopPropagation();
    if (togglePickedRow(row)) return;
    const { kind, id } = rowIdentity(row);
    mode = "select";
    selected.set(key(kind, id), { kind, id });
    render();
  }

  function context(event) {
    if (mode === "trash") return;
    const entry = event.target.closest("[data-organizer-entry]");
    const folder = event.target.closest("[data-organizer-folder]");
    const tree = getTree();
    const id = entry?.dataset.organizerEntry ?? folder?.dataset.organizerFolder ?? "";
    const kind = entry ? "entry" : "folder";
    const target = directoryItem(tree, kind, id);
    const parent = target?.parent ?? null;
    event.preventDefault();
    organizerControls();
    const options = [["create", "新建文件夹"]];
    if (target) options.push(["rename", "重命名"], ["move", "移动到…"], ["delete", "删除"]);
    menu.replaceChildren(...options.map(([action, label]) => {
      const button = document.createElement("button");
      button.type = "button";
      button.setAttribute("role", "menuitem");
      button.textContent = label;
      button.onclick = () => {
        menu.hidden = true;
        if (action === "create" && folder && !entry) folder.open = true;
        openFolderEdit({ action, kind: action === "create" ? "folder" : kind, id: action === "create" ? "" : id,
          target, parent: action === "create" && folder && !entry ? id : parent,
          items: target ? [payload(kind, id, target)] : [], directory, getTree, renameEntry, root });
      };
      return button;
    }));
    menu.hidden = false;
    const anchor = event.target.getBoundingClientRect();
    const keyboard = !event.clientX && !event.clientY;
    menu.style.left = `${Math.max(4, Math.min(keyboard ? anchor.left : event.clientX, innerWidth - menu.offsetWidth - 4))}px`;
    menu.style.top = `${Math.max(4, Math.min(keyboard ? anchor.bottom : event.clientY, innerHeight - menu.offsetHeight - 4))}px`;
    if (keyboard) menu.firstElementChild.focus();
  }
  root.addEventListener("click", modifierSelect, true);
  root.addEventListener("contextmenu", context);
  return {
    decorate,
    toggleEntrySelection: togglePickedRow,
    dispose() {
      disposeDrag();
      root.removeEventListener("click", modifierSelect, true);
      root.removeEventListener("contextmenu", context);
    },
  };
}

export function mountFolderBrowser(trigger, menu, { directory, buildTree, select, renameEntry, updateTrigger, choiceAttribute, showCreate }) {
  const root = trigger.parentElement;
  let entries = [], selected = "", tree = buildTree(entries, directory.state);
  const openFolders = new Map();
  const value = entry => entry.id ?? entry.name;
  const inside = eventTarget => eventTarget && (
    root.contains(eventTarget) || eventTarget.closest?.(".folder-action-menu, .folder-edit-dialog"));

  function render() {
    for (const folder of menu.querySelectorAll("[data-organizer-folder]")) {
      openFolders.set(folder.dataset.organizerFolder, folder.open);
    }
    tree = buildTree(entries, directory.state);
    const current = entries.find(entry => value(entry) === selected);
    updateTrigger?.(current, current ? tree.items.get(current.name).label : "");
    menu.innerHTML = renderFolderTree(tree, {
      openFolder: folder => openFolders.get(folder.key) ?? folder.descendants.includes(current),
      count: folder => `${folder.descendants.length} 项`,
      renderEntry(index) {
        const entry = entries[index], id = escapeHtml(value(entry));
        return `<button type="button" class="folder-browser-choice comparison-source-choice" draggable="true" data-organizer-choice="${index}" data-organizer-entry="${escapeHtml(entry.name)}" ${choiceAttribute ? `${choiceAttribute}="${id}"` : ""} ${entry === current ? 'aria-current="true"' : ""}>
          <span>${escapeHtml(tree.items.get(entry.name).label)}</span>${entry.sample_count == null ? "" : `<span>${escapeHtml(entry.sample_count)}</span>`}
        </button>`;
      },
    }) || '<div class="folder-browser-empty">暂无项目</div>';
    organizer.decorate();
  }

  function toggle(open) {
    menu.hidden = !open;
    trigger.setAttribute("aria-expanded", String(open));
    if (open) revealFolderPath(menu.querySelector('[aria-current="true"]'));
  }
  trigger.addEventListener("click", () => toggle(menu.hidden));
  trigger.addEventListener("contextmenu", event => {
    event.preventDefault();
    toggle(true);
    menu.dispatchEvent(new MouseEvent("contextmenu", { clientX: event.clientX, clientY: event.clientY, bubbles: true, cancelable: true }));
  });
  menu.addEventListener("click", event => {
    const choice = event.target.closest("[data-organizer-choice]");
    if (!choice || organizer.toggleEntrySelection(choice)) return;
    toggle(false);
    trigger.focus();
    select(value(entries[Number(choice.dataset.organizerChoice)]));
  });
  document.addEventListener("pointerdown", event => {
    if (!menu.hidden && !inside(event.target)) toggle(false);
  });
  root.addEventListener("focusout", event => {
    if (event.relatedTarget && !inside(event.relatedTarget)) toggle(false);
  });
  root.addEventListener("keydown", event => {
    if (event.key !== "Escape" || menu.hidden) return;
    event.preventDefault();
    toggle(false);
    trigger.focus();
  });
  directory.subscribe(render);
  const organizer = mountFolderContext(menu, { directory, getTree: () => tree, renameEntry, render, showCreate });
  return (items, selection) => {
    entries = items;
    selected = selection;
    render();
  };
}
