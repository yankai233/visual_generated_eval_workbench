import { mountBenchmarkImageViewer } from "./benchmark-image-viewer.js?v=3";

const escapeHtml = (value) => String(value ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#039;");
const sampleGroups = sample => sample.subset_group ? [{ id: sample.subset_group, label: sample.subset_group_label }, ...(sample.subset_aliases || [])] : [];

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
  let samples = [], draft = new Set(), page = Math.max(1, Number(initial.page) || 1), ready = false;
  const pendingRemoval = new Set();
  const pageSize = 50;
  $("#benchmarkDialogTitle").textContent = name;
  $("#sampleSearch").value = initial.query || "";
  $("#sampleTaskFilter").value = initial.task || "";
  $("#sampleReferenceFilter").value = initial.reference || "";
  $("#sampleList").textContent = "加载中…";
  $("#applyBenchmarkSamplesBtn").disabled = true;
  if (removeSample) $("#sampleGroupFilter").setAttribute("aria-label", "按光照问题筛选");
  const remember = () => {
    if (ready) save({ query: $("#sampleSearch").value, task: $("#sampleTaskFilter").value,
      reference: $("#sampleReferenceFilter").value, group: $("#sampleGroupFilter").value,
      subset: $("#sampleSubsetFilter").value, page, draftIds: [...draft] });
  };

  function updateSubsetOptions(selected = "") {
    const group = $("#sampleGroupFilter").value;
    const subsets = new Map();
    samples.filter(sample => sampleGroups(sample).some(item => item.id === group)).forEach(sample => {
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
    $("#onlyFilteredSamplesBtn").hidden = !groups.size;
    const allLabel = removeSample ? "全部光照问题" : "全部子集";
    $("#sampleGroupFilter").innerHTML = `<option value="">${allLabel}</option>` + [...groups].map(([id, group]) => `<option value="${escapeHtml(id)}">${escapeHtml(group.label)}（${group.count}）</option>`).join("");
    $("#sampleGroupFilter").value = groups.has(selected) ? selected : groups.size === 1 ? groups.keys().next().value : "";
  }

  function filtered() {
    const query = $("#sampleSearch").value.trim().toLowerCase();
    const task = $("#sampleTaskFilter").value;
    const reference = $("#sampleReferenceFilter").value;
    const subset = $("#sampleSubsetFilter").value;
    const group = $("#sampleGroupFilter").value;
    return samples.filter((sample) => {
      const hasReference = Boolean(sample.extra?.has_ground_truth === true || sample.extra?.reference_output_path || sample.extra?.target_image_path);
      return (!task || sample.task_type === task)
        && (!group || sampleGroups(sample).some(item => item.id === group))
        && (!subset || sample.subset_id === subset)
        && (!reference || (reference === "with" ? hasReference : !hasReference))
        && (!query || `${sample.id} ${sample.extra?.title || ""} ${sample.extra?.display_note || ""} ${removeSample ? "" : sample.prompt}`.toLowerCase().includes(query));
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
      <span class="sample-copy"><strong>${escapeHtml(sample.extra?.title ? `${sample.source_sample_id || sample.id} · ${sample.extra.title}` : sample.source_sample_id || sample.id)}</strong>${sample.subset_label ? `<small>${escapeHtml(sample.subset_label)}</small>` : ""}${!removeSample && sample.prompt?.trim() ? `<p>${escapeHtml(sample.prompt)}</p>` : ""}${sampleImages(sample)}${sample.extra?.display_note ? `<small>${escapeHtml(sample.extra.display_note)}</small>` : sample.task_type === "CanvasEdit" ? `<small>${escapeHtml(sample.extra?.difficulty || "")} · 原创合成场景 · 无目标 GT</small>` : ""}</span>
      ${removeSample ? `<button type="button" class="danger-button sample-delete" data-sample-delete="${escapeHtml(sample.id)}" aria-label="删除样本 ${escapeHtml(sample.id)}" ${pendingRemoval.has(sample.id) ? "disabled" : ""}>${pendingRemoval.has(sample.id) ? "删除中" : "删除"}</button>` : `<span class="task-tag">${escapeHtml(sample.task_type === "LightGuidedRelighting" ? "光源引导的重打光" : sample.task_type)}</span>`}</label>`).join("") : '<div class="empty-state">没有匹配的样本</div>';
    $("#sampleCount").textContent = `已选 ${draft.size} / ${samples.length}`;
    $("#samplePageLabel").textContent = `${page} / ${pages}`;
    $("#prevSamplesBtn").disabled = page <= 1;
    $("#nextSamplesBtn").disabled = page >= pages;
    $("#sampleFilterCount").textContent = `${visible.length} 个样本`;
  }


  const refresh = () => { renderSamples(); remember(); };
  $("#sampleGroupFilter").addEventListener("change", () => { updateSubsetOptions(); page = 1; refresh(); });
  for (const [id, event] of [["sampleSearch", "input"], ["sampleTaskFilter", "change"], ["sampleReferenceFilter", "change"], ["sampleSubsetFilter", "change"]]) {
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
      const initialGroup = initial.group ?? (initial.subset ? samples.find(sample => sample.subset_id === initial.subset)?.subset_group : undefined);
      updateGroupOptions(initialGroup);
      updateSubsetOptions(initial.subset);
      const valid = new Set(samples.map(sample => sample.id));
      draft = new Set((initial.draftIds || [...selected]).filter(id => valid.has(id)));
      ready = true; refresh(); $("#applyBenchmarkSamplesBtn").disabled = false;
    },
    dispose() {
      imageViewer.dispose(); host.remove(); document.body.classList.remove("benchmark-samples-active");
      document.title = previousTitle; window.scrollTo(0, previousScroll);
    },
  };
}
