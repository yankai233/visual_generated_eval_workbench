const taskFolders = new Map([
  ["T2I", "文生图"], ["TI2I", "单图编辑"], ["MultiReference", "多参考图生成"],
  ["CanvasEdit", "画布编辑"], ["Outpainting", "扩图"],
  ["Relighting", "重打光"], ["LightGuidedRelighting", "重打光"],
  ["LightGuidedVideoRelighting", "重打光"], ["BackgroundRelighting", "重打光"],
]);

const benchmarkFolders = new Map([
  ["t2i", ["文生图"]], ["ti2i", ["单图编辑"]], ["multi_reference", ["多参考图生成"]],
  ["canvas_instruction_edit", ["画布编辑"]],
  ["canvas_multi_object", ["画布编辑", "多对象编辑"]],
  ["canvas_multi_object_flux3_boxes", ["画布编辑", "多对象编辑"]],
  ["robot_reference_generation", ["机器人图像生成"]],
  ["robot_interact_target_generation", ["机器人图像生成"]],
  ["auto_relight_s", ["重打光"]],
  ["auto_relight", ["重打光"]],
  ["auto_relight_test", ["重打光"]],
  ["auto_relight_test_prompt", ["重打光"]],
  ["auto_relight_compare1", ["重打光"]],
  ["auto_relight_compare1_portraits", ["重打光"]],
  ["ic_bench_single", ["重打光", "IC-Light"]],
  ["ic_light_background", ["重打光", "IC-Light"]],
  ["ic_light_direction_showcase", ["重打光", "IC-Light"]],
  ["ic_light_background_showcase", ["重打光", "IC-Light"]],
  ["livelight_night_showcase", ["重打光", "LiveLight"]],
  ["livelight_video", ["重打光", "LiveLight"]],
  ["users", ["自定义"]],
]);

export function buildBenchmarkFolders(entries) {
  const folders = new Map();
  entries.forEach((entry, index) => {
    const family = entry.name.replace(/_v\d+$/i, "");
    const taskNames = new Set((entry.task_types || []).map(task => taskFolders.get(task) || task));
    const taskFolder = taskNames.size > 1 ? "多任务" : taskNames.values().next().value || "其他";
    const path = benchmarkFolders.get(family) || (family === entry.name ? [taskFolder] : [taskFolder, family]);
    let siblings = folders;
    let folder;
    for (const [level, label] of path.entries()) {
      if (!siblings.has(label)) {
        siblings.set(label, { label, key: JSON.stringify(path.slice(0, level + 1)),
          descendants: [], leaves: [], children: new Map() });
      }
      folder = siblings.get(label);
      folder.descendants.push(entry);
      siblings = folder.children;
    }
    folder.leaves.push(index);
  });
  return folders;
}
