import { buildBenchmarkFolders } from "./benchmark-folders.js?v=2";

export function mountComparisonSources(root, selectSource, escapeHtml) {
  const trigger = root.querySelector("#sourcePickerButton");
  const menu = root.querySelector("#sourcePickerMenu");

  function toggle(open) {
    menu.hidden = !open;
    trigger.setAttribute("aria-expanded", String(open));
  }

  trigger.addEventListener("click", () => toggle(menu.hidden));
  menu.addEventListener("click", (event) => {
    const choice = event.target.closest("[data-source-id]");
    if (!choice) return;
    toggle(false);
    trigger.focus();
    selectSource(choice.dataset.sourceId);
  });
  document.addEventListener("pointerdown", (event) => {
    if (!root.contains(event.target)) toggle(false);
  });
  root.addEventListener("focusout", (event) => {
    if (event.relatedTarget && !root.contains(event.relatedTarget)) toggle(false);
  });
  root.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || menu.hidden) return;
    event.preventDefault();
    toggle(false);
    trigger.focus();
  });

  return (sources, selectedId) => {
    const entries = sources.map(source => ({
      ...source,
      label: source.id === "benchmark:auto_relight_v2" ? "单图自动重打光_v2" : source.label,
      name: source.id.startsWith("task:")
        ? source.id.slice(5).replaceAll("-", "_")
        : source.id.replace(/^benchmark:/, ""),
    }));
    const selected = entries.find(entry => entry.id === selectedId);
    trigger.textContent = selected ? `${selected.label} · ${selected.sample_count}` : "暂无生成结果";
    trigger.disabled = !entries.length;

    function renderFolders(folders) {
      return [...folders.values()].map(folder => {
        const open = folder.descendants.includes(selected);
        const leaves = folder.leaves.map(index => {
          const entry = entries[index];
          return `<button type="button" class="comparison-source-choice" data-source-id="${escapeHtml(entry.id)}" ${entry === selected ? 'aria-current="true"' : ""}>
            <span>${escapeHtml(entry.label)}</span><span>${escapeHtml(entry.sample_count)}</span>
          </button>`;
        }).join("");
        return `<details class="benchmark-folder" ${open ? "open" : ""}>
          <summary><span class="benchmark-folder-icon" aria-hidden="true"></span><strong>${escapeHtml(folder.label)}</strong><span class="benchmark-folder-count">${folder.descendants.length} 项</span></summary>
          <div class="benchmark-folder-content">${renderFolders(folder.children)}${leaves}</div>
        </details>`;
      }).join("");
    }

    menu.innerHTML = renderFolders(buildBenchmarkFolders(entries));
  };
}
