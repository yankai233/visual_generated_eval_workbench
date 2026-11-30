import { mountBenchmarkImageViewer } from "./benchmark-image-viewer.js?v=4";
import { cachedChinese, promptMarkup, translatePrompts } from "./display-prompt.js?v=1";

const escapeHtml = (value) => String(value ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#039;");
const originalPrompt = sample => sample.prompt_original || sample.extra?.prompts?.en || sample.prompt || "";
const displayPrompt = sample => sample.prompt_zh || sample.extra?.display_prompt || sample.extra?.prompts?.zh || cachedChinese(originalPrompt(sample));
const portraitGroups = new Map([
  ["black", "黑人"], ["east_southeast_asian", "东亚／东南亚裔"],
  ["white", "白人"], ["other_or_unconfirmed", "其他／待确认"],
]);
const relightVariants = new Map([["automatic", "自动重打光"], ["specified", "指定光型／控光"], ["restoration", "联合修复与重打光"]]);
const relightFilters = [
  ["sampleDegradationLevel", "degradation_level", "全部退化程度"],
  ["sampleDifficultyLevel", "difficulty_level", "全部任务难度"],
  ["sampleDegradationType", "degradation_types", "全部退化类别"],
  ["sampleRelightVariant", "task_variant", "全部任务模式"],
  ["sampleLightingScenario", "lighting_scenario", "全部布光场景"],
];

function relightTags(extra = {}) {
  if (!extra.degradation_level) return "";
  const labels = [extra.degradation_level, extra.difficulty_level, relightVariants.get(extra.task_variant),
    extra.lighting_scenario, ...(extra.degradation_types || [])].filter(Boolean);
  return `<small class="sample-relight-tags">${escapeHtml(labels.join(" · "))}</small>`;
}
const sampleGroups = sample => {
  if (sample.subset_group) return [{ id: sample.subset_group, label: sample.subset_group_label }, ...(sample.subset_aliases || [])];
  const id = sample.extra?.portrait_group;
  return portraitGroups.has(id) ? [{ id, label: portraitGroups.get(id) }] : [];
};

function lightingDetails(annotations) {
  if (!annotations) return "";
  const sections = [["I_src 输入", annotations.I_src], ["GT 参考", annotations.GT]].map(([title, item]) => {
    const fields = [["光位与光型", item.placement_and_pattern], ["控光方法", item.control],
      ...Object.entries(item.traits), ["其他可见现象", item.observations]];
    const rows = fields.filter(([, values]) => values.length).map(([label, values]) =>
      `<dt>${escapeHtml(label)}</dt><dd>${escapeHtml(values.join("、"))}</dd>`).join("");
    return `<div><strong>${title}</strong>${rows ? `<dl>${rows}</dl>` : "<small>暂无可确认属性</small>"}</div>`;
  });
  return `<details class="sample-lighting"><summary>光照标注</summary><div class="sample-lighting-pair">${sections.join("")}</div></details>`;
}

export function mountBenchmarkSamplesPage(name, initial, { apply, cancel, save, removeSample }) {
  const host = document.createElement("benchmark-samples-page");
  const root = host.attachShadow({ mode: "open" });
  root.append(document.querySelector("#benchmarkSamplesPageTemplate").content.cloneNode(true));
  document.body.append(host);
  document.body.classList.add("benchmark-samples-active");
  const previousTitle = document.title;
  const previousScroll = window.scrollY;
  document.title = `${name} · 筛选样本`;
  window.scrollTo(0, 0);
  const $ = selector => root.querySelector(selector);
  const imageViewer = mountBenchmarkImageViewer(root);
  const taskFilter = $("#sampleTaskFilter");
  const sidebar = $("#sampleFilters"), sidebarToggle = $("#toggleSampleFilters");
  const sidebarKey = "workbench.benchmark-filters-collapsed";
  let sidebarCollapsed = false;
  try { sidebarCollapsed = sessionStorage.getItem(sidebarKey) === "true"; } catch {}

  function renderSidebar() {
    if (sidebarCollapsed && sidebar.contains(root.activeElement)) sidebarToggle.focus();
    sidebar.hidden = $("#sampleFilterTitle").hidden = sidebarCollapsed;
    $("#benchmarkSamplesPage").classList.toggle("sample-filters-collapsed", sidebarCollapsed);
    const label = sidebarCollapsed ? "展开筛选侧边栏" : "收起筛选侧边栏";
    sidebarToggle.setAttribute("aria-expanded", String(!sidebarCollapsed));
    sidebarToggle.setAttribute("aria-label", label);
    sidebarToggle.title = `${label}（Ctrl / ⌘ + B）`;
  }

  function toggleSidebar() {
    sidebarCollapsed = !sidebarCollapsed;
    try { sessionStorage.setItem(sidebarKey, String(sidebarCollapsed)); } catch {}
    renderSidebar();
  }

  function onSidebarShortcut(event) {
    if (event.defaultPrevented || event.repeat || event.altKey || event.shiftKey || $("#benchmarkImageDialog").open ||
        !(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "b") return;
    event.preventDefault();
    toggleSidebar();
  }

  sidebarToggle.onclick = toggleSidebar;
  document.addEventListener("keydown", onSidebarShortcut);
  renderSidebar();

  let filterBySubject = false;
  let samples = [], draft = new Set(), page = Math.max(1, Number(initial.page) || 1), ready = false;
  const pendingRemoval = new Set();
  const pageSize = 50;
  $("#benchmarkDialogTitle").textContent = name;
  $("#sampleSearch").value = initial.query || "";
  $("#sampleReferenceFilter").value = initial.reference || "";
  $("#sampleList").textContent = "加载中…";
  $("#applyBenchmarkSamplesBtn").disabled = true;
  if (removeSample) $("#sampleGroupFilter").setAttribute("aria-label", "按光照问题筛选");
  const remember = () => {
    if (ready) save({ query: $("#sampleSearch").value, task: taskFilter.value,
      reference: $("#sampleReferenceFilter").value, group: $("#sampleGroupFilter").value,
      subset: $("#sampleSubsetFilter").value, page, draftIds: [...draft],
      relight: Object.fromEntries(relightFilters.map(([id, key]) => [key, $("#" + id).value])) });
  };

  function updateRelightOptions() {
    for (const [id, key, all] of relightFilters) {
      const select = $("#" + id);
      const options = [...new Set(samples.flatMap(sample => sample.extra?.[key] || []))].sort();
      select.hidden = !options.length;
      select.replaceChildren(new Option(all, ""), ...options.map(value => new Option(relightVariants.get(value) || value, value)));
      const saved = initial.relight?.[key];
      select.value = options.includes(saved) ? saved : "";
    }
  }

  function updateSubsetOptions(selected = "") {
    const group = $("#sampleGroupFilter").value;
    const subsets = new Map();
    samples.filter(sample => sample.subset_id && sampleGroups(sample).some(item => item.id === group)).forEach(sample => {
      const subset = subsets.get(sample.subset_id) || { label: sample.subset_label, count: 0 };
      subset.count++; subsets.set(sample.subset_id, subset);
    });
    $("#sampleSubsetFilter").hidden = subsets.size <= 1;
    $("#sampleSubsetFilter").innerHTML = '<option value="">全部测试集</option>' + [...subsets].map(([id, subset]) => `<option value="${escapeHtml(id)}">${escapeHtml(subset.label)}（${subset.count}）</option>`).join("");
    $("#sampleSubsetFilter").value = subsets.size > 1 && subsets.has(selected) ? selected : "";
  }

  function updateGroupOptions(selected) {
    const groups = new Map();
    samples.forEach(sample => {
      sampleGroups(sample).forEach(item => {
        const group = groups.get(item.id) || { label: item.label, count: 0 };
        group.count++; groups.set(item.id, group);
      });
    });
    $("#sampleGroupFilter").hidden = groups.size <= 1;
    $("#onlyFilteredSamplesBtn").hidden = !groups.size && !filterBySubject;
    const byPortraitGroup = groups.size > 0 && [...groups.keys()].every(id => portraitGroups.has(id));
    const allLabel = byPortraitGroup ? "全部人群" : removeSample ? "全部光照问题" : "全部子集";
    const options = byPortraitGroup ? [...portraitGroups.keys()].filter(id => groups.has(id)).map(id => [id, groups.get(id)]) : [...groups];
    if (byPortraitGroup) $("#sampleGroupFilter").setAttribute("aria-label", "按人群筛选");
    $("#sampleGroupFilter").innerHTML = `<option value="">${allLabel}</option>` + options.map(([id, group]) => `<option value="${escapeHtml(id)}">${escapeHtml(group.label)}（${group.count}）</option>`).join("");
    $("#sampleGroupFilter").value = groups.has(selected) ? selected : groups.size === 1 ? groups.keys().next().value : "";
  }

  function filtered() {
    const query = $("#sampleSearch").value.trim().toLowerCase();
    const task = taskFilter.value;
    const reference = $("#sampleReferenceFilter").value;
    const subset = $("#sampleSubsetFilter").value;
    const group = $("#sampleGroupFilter").value;
    const relight = relightFilters.map(([id, key]) => [key, $("#" + id).value]).filter(([, value]) => value);
    return samples.filter((sample) => {
      const hasReference = Boolean(sample.extra?.has_ground_truth === true || sample.extra?.reference_output_path || sample.extra?.target_image_path);
      const sampleTask = filterBySubject ? sample.extra?.relighting_subject : sample.task_type;
      return (!task || sampleTask === task)
        && (!group || sampleGroups(sample).some(item => item.id === group))
        && (!subset || sample.subset_id === subset)
        && relight.every(([key, value]) => [sample.extra?.[key]].flat().includes(value))
        && (!reference || (reference === "with" ? hasReference : !hasReference))
        && (!query || `${sample.id} ${sample.extra?.title || ""} ${sample.extra?.display_note || ""} ${originalPrompt(sample)} ${displayPrompt(sample)}`.toLowerCase().includes(query));
    });
  }

  function sampleImages(sample) {
    const canvas = sample.task_type === "CanvasEdit";
    const labeled = canvas || Boolean(sample.preview_images?.length);
    const assets = sample.preview_images?.length ? sample.preview_images : (sample.input_image_urls || []).map((url, i) => ({
      url, thumbnail_url: sample.input_thumbnail_urls?.[i] || url,
      label: canvas ? i === 0 ? "干净原图" : "画布指令" : "参考图",
    }));
    if (!assets.length) return "";
    return `<span class="sample-thumbnails ${labeled ? "canvas-thumbnails" : ""}">${assets.slice(0, 3).map((asset, i) => `<button type="button" class="sample-image-open" data-sample-preview="${escapeHtml(sample.id)}" data-image-index="${i}" title="查看${escapeHtml(asset.label)}"><img src="${escapeHtml(asset.thumbnail_url || asset.url)}" loading="${canvas ? "eager" : "lazy"}" alt="${escapeHtml(asset.label)}" />${labeled ? `<span>${escapeHtml(asset.label)} ⤢</span>` : ""}</button>`).join("")}</span>`;
  }

  function renderSamples() {
    const visible = filtered();
    const pages = Math.max(1, Math.ceil(visible.length / pageSize));
    page = Math.min(page, pages);
    const rows = visible.slice((page - 1) * pageSize, page * pageSize);
    $("#sampleList").innerHTML = rows.length ? rows.map((sample) => `<label class="sample-item">
      <input type="checkbox" data-sample-id="${escapeHtml(sample.id)}" ${draft.has(sample.id) ? "checked" : ""} />
      <span class="sample-copy"><strong>${escapeHtml(sample.source_sample_id || sample.id)}</strong>${promptMarkup(sample.extra?.title)}${sample.subset_label || portraitGroups.has(sample.extra?.portrait_group) ? `<small>${escapeHtml(sample.subset_label || portraitGroups.get(sample.extra?.portrait_group))}</small>` : ""}${relightTags(sample.extra)}${promptMarkup(originalPrompt(sample), displayPrompt(sample), { fold: true })}${promptMarkup(sample.negative_prompt, "", { label: "负向提示词", fold: true })}${sampleImages(sample)}${lightingDetails(sample.extra?.lighting_annotations)}${sample.extra?.display_note ? promptMarkup(sample.extra.display_note) : sample.task_type === "CanvasEdit" ? `<small>原创合成场景 · 无目标 GT</small>${promptMarkup(sample.extra?.difficulty, "", { label: "难度" })}` : ""}</span>
      ${removeSample ? `<button type="button" class="danger-button sample-delete" data-sample-delete="${escapeHtml(sample.id)}" aria-label="删除样本 ${escapeHtml(sample.id)}" ${pendingRemoval.has(sample.id) ? "disabled" : ""}>${pendingRemoval.has(sample.id) ? "删除中" : "删除"}</button>` : `<span class="task-tag">${escapeHtml(sample.task_type === "LightGuidedRelighting" ? "光源引导的重打光" : sample.task_type)}</span>`}</label>`).join("") : '<div class="empty-state">没有匹配的样本</div>';
    $("#sampleCount").textContent = `已选 ${draft.size} / ${samples.length}`;
    $("#samplePageLabel").textContent = `${page} / ${pages}`;
    $("#prevSamplesBtn").disabled = page <= 1;
    $("#nextSamplesBtn").disabled = page >= pages;
    $("#sampleFilterCount").textContent = `${visible.length} 个样本`;
    translatePrompts($("#sampleList"));
  }


  const refresh = () => { renderSamples(); remember(); };
  $("#sampleGroupFilter").addEventListener("change", () => { updateSubsetOptions(); page = 1; refresh(); });
  for (const [id, event] of [["sampleSearch", "input"], ["sampleTaskFilter", "change"], ["sampleReferenceFilter", "change"], ["sampleSubsetFilter", "change"],
    ...relightFilters.map(([id]) => [id, "change"])]) {
    $("#" + id).addEventListener(event, () => { page = 1; refresh(); });
  }
  $("#sampleList").addEventListener("change", event => {
    const id = event.target.dataset.sampleId;
    if (!id) return;
    event.target.checked ? draft.add(id) : draft.delete(id);
    $("#sampleCount").textContent = `已选 ${draft.size} / ${samples.length}`;
    remember();
  });
  $("#sampleList").addEventListener("click", async event => {
    const button = event.target.closest("[data-sample-preview], [data-sample-delete]");
    if (!button) return;
    event.preventDefault(); event.stopPropagation();
    if (button.hasAttribute("data-sample-delete")) {
      const id = button.dataset.sampleDelete;
      if (pendingRemoval.has(id) || !window.confirm(`删除样本 ${id}？样本将从此 Benchmark 移除。`)) return;
      pendingRemoval.add(id);
      $("#benchmarkFilterError").textContent = "";
      renderSamples();
      try {
        await removeSample(id);
        samples = samples.filter(sample => sample.id !== id);
        draft.delete(id);
        const subset = $("#sampleSubsetFilter").value;
        updateGroupOptions($("#sampleGroupFilter").value);
        updateSubsetOptions(subset);
      } catch (error) {
        $("#benchmarkFilterError").textContent = error.message;
      } finally {
        pendingRemoval.delete(id);
        if (host.isConnected) refresh();
      }
      return;
    }
    const sample = samples.find(item => item.id === button.dataset.samplePreview);
    if (sample) imageViewer.open(sample, button.dataset.imageIndex);
  });
  $("#allBenchmarkSamplesBtn").onclick = () => { filtered().forEach(sample => draft.add(sample.id)); refresh(); };
  $("#clearBenchmarkSamplesBtn").onclick = () => { filtered().forEach(sample => draft.delete(sample.id)); refresh(); };
  $("#onlyFilteredSamplesBtn").onclick = () => { draft = new Set(filtered().map(sample => sample.id)); refresh(); };
  $("#prevSamplesBtn").onclick = () => { if (page > 1) { page--; refresh(); $("#sampleList").scrollIntoView({ block: "start" }); } };
  $("#nextSamplesBtn").onclick = () => { page++; refresh(); $("#sampleList").scrollIntoView({ block: "start" }); };
  $("#applyBenchmarkSamplesBtn").onclick = () => { if (ready) apply(new Set(draft)); };
  root.querySelectorAll("[data-close-samples]").forEach(button => { button.onclick = cancel; });
  return {
    setSamples(loaded, selected, error) {
      if (error) { $("#benchmarkFilterError").textContent = error; $("#sampleList").textContent = "样本加载失败，请返回后重试。"; return; }
      samples = loaded;
      filterBySubject = samples.some(sample => sample.extra?.relighting_subject);
      if (filterBySubject) {
        taskFilter.replaceChildren(new Option("全部任务", ""), new Option("人物", "portrait"), new Option("景物", "scene"));
        taskFilter.setAttribute("aria-label", "筛选重打光主体");
      }
      taskFilter.value = [...taskFilter.options].some(option => option.value === initial.task) ? initial.task : "";
      const initialGroup = initial.group ?? (initial.subset ? samples.find(sample => sample.subset_id === initial.subset)?.subset_group : undefined);
      updateGroupOptions(initialGroup);
      updateSubsetOptions(initial.subset);
      updateRelightOptions();
      const valid = new Set(samples.map(sample => sample.id));
      draft = new Set((initial.draftIds || [...selected]).filter(id => valid.has(id)));
      ready = true; refresh(); $("#applyBenchmarkSamplesBtn").disabled = false;
    },
    dispose() {
      document.removeEventListener("keydown", onSidebarShortcut);
      imageViewer.dispose(); host.remove(); document.body.classList.remove("benchmark-samples-active");
      document.title = previousTitle; window.scrollTo(0, previousScroll);
    },
  };
}
