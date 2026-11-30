import { mountBenchmarkSamplesPage } from "./benchmark-samples-page.js?v=15";
import { buildBenchmarkFolders } from "./benchmark-folders.js?v=13";
import { folderDirectory, mountFolderContext, renderFolderTree } from "./folder-organizer.js?v=6";

const backgroundBenchmarks = new Set(["ic_light_official_fbc", "ic_light_real_backgrounds", "ic_light_real_portraits_fbc"]);

const icLightSubsets = new Map([
  ["ic_light_official_fc", "官方样例 · 单图重打光"],
  ["ic_light_official_fbc", "官方样例 · 前景＋背景"],
  ["ic_light_real_mit", "MIT · 真实室内场景"],
  ["ic_light_real_wildrelight", "WildRelight · 真实室外场景"],
  ["ic_light_real_backgrounds", "真实背景组合"],
  ["ic_light_real_portraits_fbc", "真实人像＋背景"],
]);
const relightSubsets = new Map([
  ...[...icLightSubsets].map(([name, label]) => [name, { label, group: "ic_light", groupLabel: "IC-Light" }]),
  ...[["relighting_direction_v1", "光照方向"], ["relighting_color_v1", "光照颜色"], ["relighting_intensity_v1", "光照强度"]]
    .map(([name, label]) => [name, { label, group: name, groupLabel: label }]),
]);
const groupedId = (name, id) => `${name}::${id}`;

const escapeHtml = (value) => String(value ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#039;");

export function mountBenchmarkPicker(root, bootstrap, initial, changed) {
  const $ = (selector) => root.querySelector(selector);
  const order = new Map([["t2i", 0], ["ti2i", 1], ["multi_reference", 2], ["canvas_multi_object_v1", 3], ["canvas_instruction_edit", 4], ["demo", 99]]);
  const available = bootstrap.benchmarks.filter((item) => !item.error).sort((a, b) => (order.get(a.name) ?? 50) - (order.get(b.name) ?? 50) || a.name.localeCompare(b.name, undefined, { numeric: true }));
  const savedRows = Array.isArray(initial.benchmarks) ? initial.benchmarks : null;
  const entries = available.map((item, index) => {
    const saved = savedRows?.find((row) => row?.name === item.name);
    const legacy = initial.benchmark === item.name;
    const ids = saved ? saved.sample_ids : legacy ? initial.selectedSamples : null;
    const label = ({ic_light_direction_showcase: "IC-Light · 无背景／四方向", ic_light_background_showcase: "IC-Light · 有背景／四背景", livelight_night_showcase: "LiveLight · 夜景光源位置与颜色", auto_relight_s: "单图自动重打光", auto_relight_v2: "单图自动重打光_v2"})[item.name];
    return { ...item, label, language: (saved?.language || (legacy ? initial.language : "zh")) === "en" ? "en" : "zh", checked: savedRows ? Boolean(saved && saved.enabled !== false) : initial.benchmark ? legacy : index === 0,
      ids: Array.isArray(ids) ? new Set(ids) : null, samples: null, cache: new Map(),
      removedIds: new Set(), loading: false, error: "", request: 0 };
  });
  const groupedMembers = [...relightSubsets.keys()].map(name => entries.find(entry => entry.name === name)).filter(Boolean);
  if (groupedMembers.length) {
    const first = entries.findIndex(entry => groupedMembers.includes(entry));
    const groups = [["ic_bench_single", "ic-bench-单图", false], ["ic_light_background", "ic-light-背景重打光", true]].flatMap(([name, label, background]) => {
      const members = groupedMembers.filter(entry => backgroundBenchmarks.has(entry.name) === background);
      if (!members.length) return [];
      const selected = members.filter(entry => entry.checked);
      return [{ ...members[0], name, label, members,
        sample_count: members.reduce((sum, entry) => sum + entry.sample_count, 0),
        language: (selected[0] || members[0]).language, checked: selected.length > 0,
        ids: null, cache: new Map(), pendingMembers: (savedRows || initial.benchmark) && selected.length ? selected : members }];
    });
    for (let index = entries.length - 1; index >= 0; index--) {
      if (groupedMembers.includes(entries[index])) entries.splice(index, 1);
    }
    entries.splice(first, 0, ...groups);
    if (!savedRows && !initial.benchmark) entries.forEach((entry, index) => { entry.checked = index === 0; });
  }
  let disabled = false;
  let disposed = false;
  let pageView = null, pageEntry = null;
  const routePrefix = "#benchmark-samples?";
  const directory = folderDirectory("benchmark");
  let folders = buildBenchmarkFolders(entries, directory.state);
  const list = $("#benchmarkList");
  const folderStates = new Map();
  const unsubscribe = directory.subscribe(() => { render(); notify(); });
  const organizer = mountFolderContext(list, { directory, getTree: () => folders, render });

  function notify() { if (!disposed) changed(); }
  const enabledEntries = () => entries.filter(entry => entry.checked && !folders.items.get(entry.name)?.hidden);
  function selectedCount(entry) {
    if (entry.pendingMembers) return entry.pendingMembers.reduce((sum, member) => sum + selectedCount(member), 0);
    return entry.ids === null ? entry.sample_count : entry.ids.size;
  }

  // Keep original dataset IDs in requests and saved sessions, preserving result history.
  function selectionRows(entry) {
    if (!entry.members) return [{ name: entry.name, enabled: entry.checked, language: entry.language, sample_ids: entry.ids === null ? null : [...entry.ids] }];
    if (entry.pendingMembers) return entry.members.flatMap(member => selectionRows(member).map(row => ({ ...row, enabled: entry.checked && entry.pendingMembers.includes(member) })));
    return entry.members.map(member => ({ name: member.name, enabled: entry.checked, language: member.language,
      sample_ids: [...entry.ids].filter(id => id.startsWith(`${member.name}::`)).map(id => id.slice(member.name.length + 2)) }));
  }

  function renderEntry(index) {
    const entry = entries[index];
    const label = folders.items.get(entry.name).label;
    return `<div class="benchmark-item ${entry.checked ? "selected" : ""}" draggable="true" data-benchmark-name="${escapeHtml(entry.name)}" data-organizer-entry="${escapeHtml(entry.name)}">
      <label class="benchmark-check"><input type="checkbox" data-benchmark-check="${index}" ${entry.checked ? "checked" : ""} ${disabled ? "disabled" : ""} aria-label="选择 Benchmark ${escapeHtml(label)}" /><strong>${escapeHtml(label)}</strong></label>
      <div class="benchmark-actions"><span>${entry.loading ? "…" : `${selectedCount(entry)}/${entry.samples?.length ?? entry.sample_count}`}</span><button type="button" class="text-button" data-benchmark-filter="${index}" ${disabled ? "disabled" : ""}>${entry.deletable ? "浏览样本" : "筛选样本"}</button></div>
      <select class="benchmark-language" data-benchmark-language="${index}" aria-label="${escapeHtml(entry.name)} Prompt 语言" ${disabled ? "disabled" : ""}><option value="zh" ${entry.language === "zh" ? "selected" : ""}>中文</option><option value="en" ${entry.language === "en" ? "selected" : ""}>English</option></select>
      ${entry.error ? `<p class="benchmark-error" role="alert">${escapeHtml(entry.error)}</p>` : ""}
    </div>`;
  }

  function render() {
    for (const folder of list.querySelectorAll("[data-organizer-folder]")) {
      folderStates.set(folder.dataset.organizerFolder, folder.open);
    }
    folders = buildBenchmarkFolders(entries, directory.state);
    list.innerHTML = renderFolderTree(folders, {
      renderEntry,
      openFolder: folder => folderStates.get(folder.key) ?? folder.descendants.some(entry => entry.checked),
      count(folder) {
        const selected = folder.descendants.filter(entry => entry.checked).length;
        return selected ? `已选 ${selected} / ${folder.descendants.length}` : `${folder.descendants.length} 个 Benchmark`;
      },
    }) || '<div class="empty-state">暂无可用 Benchmark</div>';
    organizer.decorate();
  }

  async function load(entry) {
    const request = ++entry.request;
    const language = entry.members ? entry.members.map(member => member.language).join(",") : entry.language;
    entry.loading = true; entry.error = ""; entry.samples = null; render(); notify();
    try {
      let samples = entry.deletable ? null : entry.cache.get(language);
      if (!samples) {
        samples = (await Promise.all((entry.members || [entry]).map(async member => {
          const response = await fetch(`/api/benchmarks/${encodeURIComponent(member.name)}/samples?language=${member.language}`);
          const data = await response.json();
          if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "无法加载 Benchmark");
          if (member.deletable) {
            return data.samples.map(sample => ({ ...sample,
              subset_group: sample.extra?.source_issue, subset_group_label: sample.extra?.title }));
          }
          return entry.members ? data.samples.map(sample => ({ ...sample,
            id: groupedId(member.name, sample.id), source_sample_id: sample.id,
            subset_id: member.name, subset_label: relightSubsets.get(member.name).label,
            subset_group: relightSubsets.get(member.name).group,
            subset_group_label: relightSubsets.get(member.name).groupLabel })) : data.samples;
        }))).flat();
        if (!entry.deletable) entry.cache.set(language, samples);
      }
      if (disposed || request !== entry.request) return;
      if (entry.deletable) samples = samples.filter(sample => !entry.removedIds.has(sample.id));
      entry.samples = samples;
      entry.sample_count = samples.length;
      const valid = new Set(samples.map((sample) => sample.id));
      if (entry.pendingMembers) {
        entry.ids = new Set(samples.filter(sample => entry.pendingMembers.some(member => member.name === sample.subset_id && (member.ids === null || member.ids.has(sample.source_sample_id)))).map(sample => sample.id));
        entry.pendingMembers = null;
      }
      entry.ids = entry.ids === null ? valid : new Set([...entry.ids].filter((id) => valid.has(id)));
    } catch (error) {
      if (!disposed && request === entry.request) entry.error = error.message;
    } finally {
      if (!disposed && request === entry.request) { entry.loading = false; render(); notify(); }
    }
  }

  function closePage() {
    pageView?.dispose(); pageView = null; pageEntry = null;
  }

  function returnToWorkbench() {
    if (history.state?.benchmarkSamplesOwner === initial.id) history.back();
    else { history.replaceState(null, "", location.pathname + location.search); closePage(); }
  }

  function sampleRemoved({ detail }) {
    const entry = entries.find(item => item.name === detail.benchmark && item.deletable);
    if (!entry) return;
    entry.removedIds.add(detail.id);
    entry.ids?.delete(detail.id);
    if (entry.samples) entry.samples = entry.samples.filter(sample => sample.id !== detail.id);
    entry.sample_count = Math.min(entry.sample_count, detail.sample_count);
    const catalogEntry = bootstrap.benchmarks.find(item => item.name === entry.name);
    catalogEntry.sample_count = Math.min(catalogEntry.sample_count, detail.sample_count);
    render(); notify();
  }

  async function syncPage() {
    const params = new URLSearchParams(location.hash.startsWith(routePrefix) ? location.hash.slice(routePrefix.length) : "");
    if (params.get("workspace") !== initial.id) { closePage(); return; }
    const oldIcLightRoute = params.get("benchmark") === "ic_light";
    const oldRelightRoute = params.get("benchmark") === "relight";
    const draftGroup = history.state?.benchmarkSamplesDraft?.group;
    const routeName = oldIcLightRoute || oldRelightRoute
      ? (draftGroup === "relighting_background_v1" || backgroundBenchmarks.has(history.state?.benchmarkSamplesDraft?.subset) ? "ic_light_background" : "ic_bench_single")
      : params.get("benchmark");
    const entry = entries.find(item => item.name === routeName);
    if (disabled || !entry || folders.items.get(entry.name)?.hidden) { closePage(); returnToWorkbench(); return; }
    if (pageEntry === entry) return;
    closePage(); pageEntry = entry;
    const view = mountBenchmarkSamplesPage(folders.items.get(entry.name).label,
      { ...(oldIcLightRoute ? { group: "ic_light" } : {}), ...history.state?.benchmarkSamplesDraft }, {
      cancel: returnToWorkbench,
      save(draft) { history.replaceState({ ...history.state, benchmarkSamplesDraft: draft }, ""); },
      removeSample: entry.deletable ? async id => {
        const response = await fetch(`/api/benchmarks/${encodeURIComponent(entry.name)}/samples/${encodeURIComponent(id)}`, { method: "DELETE" });
        const data = await response.json();
        if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "删除样本失败");
        window.dispatchEvent(new CustomEvent("benchmark-sample-removed", { detail: { benchmark: entry.name, ...data } }));
      } : null,
      apply(ids) {
        if (disabled || disposed || pageEntry !== entry) return;
        entry.ids = ids; render(); notify(); returnToWorkbench();
      },
    });
    pageView = view;
    await load(entry);
    if (!disposed && pageView === view) view.setSamples(entry.samples || [], entry.ids || new Set(), entry.error);
  }

  function openFilter(entry) {
    if (disabled) return;
    const query = new URLSearchParams({ workspace: initial.id, benchmark: entry.name });
    history.pushState({ benchmarkSamplesOwner: initial.id }, "", `${routePrefix}${query}`);
    syncPage();
  }

  $("#benchmarkList").addEventListener("change", (event) => {
    if (disabled) return;
    if (event.target.hasAttribute("data-benchmark-check")) {
      const entry = entries[Number(event.target.dataset.benchmarkCheck)];
      entry.checked = event.target.checked;
      render(); notify();
      if (entry.checked && (!entry.samples || entry.error)) load(entry);
    } else if (event.target.hasAttribute("data-benchmark-language")) {
      const entry = entries[Number(event.target.dataset.benchmarkLanguage)];
      entry.language = event.target.value;
      entry.members?.forEach(member => { member.language = entry.language; });
      load(entry);
    }
  });
  $("#benchmarkList").addEventListener("click", (event) => {
    const button = event.target.closest("[data-benchmark-filter]");
    if (button) openFilter(entries[Number(button.dataset.benchmarkFilter)]);
  });
  window.addEventListener("hashchange", syncPage);
  window.addEventListener("benchmark-sample-removed", sampleRemoved);
  render();
  // Start after the caller has received the controller, so change callbacks are safe.
  const ready = Promise.resolve().then(() => Promise.all(entries.filter((entry) => entry.checked).map(load))).then(syncPage);
  return {
    ready,
    selectedSamples() { return enabledEntries().flatMap((entry) => (entry.samples || []).filter((sample) => entry.ids?.has(sample.id))); },
    count() { return enabledEntries().reduce((sum, entry) => sum + selectedCount(entry), 0); },
    blockers() { return enabledEntries().flatMap((entry) => entry.loading ? [`正在加载 ${entry.name}…`] : entry.error ? [`${entry.name}: ${entry.error}`] : []); },
    selections() { return enabledEntries().flatMap(selectionRows).filter(row => row.enabled && (row.sample_ids === null || row.sample_ids.length)).map(({ enabled, ...row }) => row); },
    snapshot() { return entries.flatMap(selectionRows); },
    setDisabled(value) { if (disabled !== value) { disabled = value; if (disabled && pageView) { closePage(); returnToWorkbench(); } render(); } },
    dispose() { disposed = true; unsubscribe(); organizer.dispose(); window.removeEventListener("hashchange", syncPage); window.removeEventListener("benchmark-sample-removed", sampleRemoved); closePage(); entries.forEach((entry) => { entry.request += 1; }); },
  };
}
