const shortcuts = {
  copy: ["复制格子", "Ctrl+C"],
  paste: ["粘贴格子", "Ctrl+V"],
  undo: ["撤销", "Ctrl+Z"],
  left: ["格子左移", "←"],
  right: ["格子右移", "→"],
  up: ["格子上移", "↑"],
  down: ["格子下移", "↓"],
  "row-insert-after": ["下方添加行", "Ctrl+Shift+Enter"],
  "row-remove": ["删除行", "Ctrl+Shift+Backspace"],
};
const storageKey = "canvas-board-shortcuts:v1";
const defaults = () => Object.fromEntries(Object.entries(shortcuts).map(([action, [, key]]) => [action, key]));
const arrowNames = { ArrowLeft: "←", ArrowRight: "→", ArrowUp: "↑", ArrowDown: "↓" };

function shortcutFor(event) {
  if (event.isComposing || ["Control", "Alt", "Shift", "Meta", "Escape", "Tab", "Dead"].includes(event.key)) return "";
  const modifiers = [
    event.ctrlKey && "Ctrl", event.metaKey && "Meta", event.altKey && "Alt", event.shiftKey && "Shift",
  ].filter(Boolean);
  const arrow = arrowNames[event.key];
  if (!arrow && !event.ctrlKey && !event.metaKey && !event.altKey && !/^F\d+$/.test(event.key)) return "";
  const key = arrow || (event.key === " " ? "Space" : event.key.length === 1 ? event.key.toUpperCase() : event.key);
  return [...modifiers, key].join("+");
}

export function mountBoardShortcuts(actions) {
  const $ = selector => document.querySelector(selector);
  const dialog = $("#boardShortcutsDialog"), list = $("#boardShortcutList"), status = $("#boardShortcutStatus");
  let keys = defaults();
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey));
    for (const action of Object.keys(keys)) {
      if (typeof saved?.[action] === "string" && saved[action]) keys[action] = saved[action];
    }
  } catch {}
  function save() {
    try {
      localStorage.setItem(storageKey, JSON.stringify(keys));
      status.textContent = "已保存到当前浏览器";
    } catch { status.textContent = "本次有效，浏览器无法保存快捷键"; }
  }
  function render() {
    list.innerHTML = Object.entries(shortcuts).map(([action, [label]]) =>
      `<label>${label}<input readonly data-shortcut="${action}" aria-label="${label}快捷键" placeholder="按下组合键" /></label>`
    ).join("");
    for (const input of list.querySelectorAll("input")) input.value = keys[input.dataset.shortcut];
  }
  $("#boardShortcutsBtn").onclick = () => { status.textContent = "点击输入框，然后按下新快捷键"; render(); dialog.showModal(); };
  $("#resetBoardShortcutsBtn").onclick = () => { keys = defaults(); render(); save(); };
  list.addEventListener("keydown", event => {
    const action = event.target.dataset.shortcut;
    if (!action || ["Tab", "Escape"].includes(event.key)) return;
    event.preventDefault();
    const key = shortcutFor(event);
    if (!key) return;
    const conflict = Object.keys(keys).find(item => item !== action && keys[item] === key);
    if (conflict) {
      status.textContent = `${key} 已用于「${shortcuts[conflict][0]}」`;
      return;
    }
    keys[action] = key;
    event.target.value = key;
    save();
  });
  document.addEventListener("keydown", event => {
    if (event.defaultPrevented || event.target.closest("input, textarea, select, [contenteditable]") || document.querySelector("dialog[open]")) return;
    const key = shortcutFor(event);
    const action = Object.keys(keys).find(item => keys[item] === key);
    if (action && actions[action]()) event.preventDefault();
  });
}
