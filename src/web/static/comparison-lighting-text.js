const source = "benchmark:auto_relight_test_v1";
const preserve = "保留原有主体、姿态、拍摄角度、取景构图和场景内容。仅返回一张编辑后的照片。";

const samples = new Map([
  ["01-method-ambient", ["环境光", "仅用柔和的环境光重新布光，去除直闪效果。"]],
  ["02-method-key", ["主光", "从画面右上方布置一盏柔和的主光。"]],
  ["03-method-fill", ["补光", "给脸部暗侧加一点柔和的补光，保留原有日光作为主光。"]],
  ["04-method-rim", ["轮廓光", "从人物后方的画面右侧增加一束轻微偏冷的轮廓光。"]],
  ["05-method-background", ["背景光", "在杯子后方的背景上打出一块柔和的亮区，保持主体受光不变。"]],
  ["06-method-negative_fill", ["负补光", "在画面右侧使用负补光，保持脸部较亮的一侧不变。"]],
  ["07-pattern-frontal", ["正面光", "用靠近镜头轴线的柔和正面光为脸部重新布光。"]],
  ["08-pattern-butterfly", ["蝴蝶光", "用经典蝴蝶光为这张人像重新布光。"]],
  ["09-pattern-loop", ["环形光", "用经典环形光为这张人像重新布光，主光位于画面右侧。"]],
  ["10-pattern-rembrandt", ["伦勃朗光", "用经典伦勃朗光为这张人像重新布光，主光位于画面右侧。"]],
  ["11-pattern-split", ["分割光", "用经典分割光为这张人像重新布光，使画面右侧的半张脸受光。"]],
  ["12-pattern-clamshell", ["贝壳光", "用经典贝壳光为这张人像重新布光。"]],
  ["13-pattern-top", ["顶光", "在人物正上方用一盏柔和的主光重新布光。"]],
  ["14-pattern-side_back", ["逆光／侧逆光", "从画面左侧、人物后方打侧逆光，重新布光。"]],
  ["15-property-direction", ["方向", "将主导光的方向改到画面左侧，保留原有光线的柔和程度和颜色。"]],
  ["16-property-intensity", ["强度", "将照在杯子上的现有主光提高约一档。"]],
  ["17-property-softness", ["软硬", "明显柔化现有光线，保持光线从画面右侧照来。"]],
  ["18-property-contrast", ["明暗对比", "降低脸部的明暗对比，保持现有光照方向。"]],
  ["19-property-temperature", ["冷暖", "让照在杯子上的光明显偏暖，方向和强度保持接近原样。"]],
  ["20-property-cast", ["色偏", "只在脸部加入轻微但可辨的洋红色光偏。"]],
  ["21-property-coverage", ["作用范围", "只给脸部加光，严格控制照射范围，保持头发、肩部和背景不变。"]],
  ["22-property-falloff", ["光线衰减", "让光线从杯子靠近镜头的正面向较远的左侧更快衰减。"]],
].map(([id, [name, prompt]]) => [`${source}:${id}`, {
  label: `${id.split("-")[0]} ${name}`,
  prompt: prompt + preserve,
  taskLabel: "单图编辑",
}]));

export function comparisonSampleText(sample) {
  return samples.get(sample.case_id) || sample;
}

export function localizedLightingCaseIds(sourceId, query) {
  if (sourceId !== source || !/\p{Script=Han}/u.test(query)) return [];
  return [...samples].filter(([, text]) => `${text.label} ${text.prompt}`.includes(query.trim())).map(([id]) => id);
}
