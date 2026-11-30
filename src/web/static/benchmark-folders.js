import { buildFolderTree } from "./folder-organizer.js?v=6";

import rules from "./benchmark-folder-rules.json?v=1" with { type: "json" };

const taskFolders = new Map(Object.entries(rules.taskFolders));
const benchmarkFolders = new Map(Object.entries(rules.benchmarkFolders));

export function benchmarkFolderPath(entry) {
  const family = entry.name.replace(/_v\d+$/i, "");
  const taskNames = new Set((entry.task_types || []).map(task => taskFolders.get(task) || task));
  const taskFolder = taskNames.size > 1 ? "多任务" : taskNames.values().next().value || "其他";
  return benchmarkFolders.get(family) || (family === entry.name ? [taskFolder] : [taskFolder, family]);
}

export function buildBenchmarkFolders(entries, directory) {
  return buildFolderTree(entries, directory, benchmarkFolderPath);
}
