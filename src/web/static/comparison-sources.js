import { buildBenchmarkFolders } from "./benchmark-folders.js?v=13";
import { folderDirectory, mountFolderBrowser } from "./folder-organizer.js?v=6";

export const relightComparisonSource = "task:auto-relight-comparison";
export const relightBenchmarks = new Map([
  ["benchmark:auto_relight_compare1", "通用对比"],
  ["benchmark:auto_relight_compare1_portraits", "人像对比"],
  ["benchmark:auto_relight_s", "完整 Benchmark"],
]);
const relightEntry = "auto_relight_comparison";

export function mountComparisonSources(root, selectSource) {
  const trigger = root.querySelector("#sourcePickerButton");
  const directory = folderDirectory("results");
  let lastCatalog;
  const render = mountFolderBrowser(trigger, root.querySelector("#sourcePickerMenu"), {
    directory,
    buildTree(entries, state) {
      const preference = state.entries[relightEntry];
      const original = [state.entries.auto_relight_compare1, state.entries.auto_relight_compare1_portraits, state.entries.auto_relight_s]
        .find(entry => entry && Object.hasOwn(entry, "parent"));
      if (original && !Object.hasOwn(preference || {}, "parent")) {
        state = { ...state, entries: { ...state.entries, [relightEntry]: { parent: original.parent, ...preference } } };
      }
      return buildBenchmarkFolders(entries, state);
    },
    select: selectSource,
    choiceAttribute: "data-source-id",
    showCreate: true,
    updateTrigger(source, label) {
      trigger.textContent = source ? `${label} · ${source.sample_count}` : "暂无生成结果";
      trigger.disabled = false;
    },
  });
  return (sources, selectedId) => {
    if (lastCatalog && lastCatalog !== sources) directory.refresh();
    lastCatalog = sources;
    const count = sources.filter(source => relightBenchmarks.has(source.id)).length;
    let added = false;
    const entries = sources.flatMap(source => {
      if (relightBenchmarks.has(source.id)) {
        if (added) return [];
        added = true;
        return [{ id: relightComparisonSource, name: relightEntry, label: "单图自动重打光对比", sample_count: `${count} 个 Benchmark` }];
      }
      return [{
        ...source,
        label: source.id === "benchmark:auto_relight_v2" ? "单图自动重打光_v2" : source.label,
        name: source.id.startsWith("task:")
          ? source.id.slice(5).replaceAll("-", "_")
          : source.id.replace(/^benchmark:/, ""),
      }];
    });
    render(entries, relightBenchmarks.has(selectedId) ? relightComparisonSource : selectedId);
  };
}
