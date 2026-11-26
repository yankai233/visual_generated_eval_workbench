> 2026-11-20新增：无背景Benchmark现12例，新增i8.webp人物左/右/上/下四方向，已全部生成。原人物及新增人物均使用参考样式灯泡，无文字条或箭头；原始模型图保留。

> 2026-11-20更新：背景3改为官方bgs/15.png夜景街道，背景4改为bgs/6.webp紫色光场，两行对应4张已重新生成。四方向输出已增加入射箭头，原始结果保留；同一画板revision3。

# IC-Light 重打光

测评台使用单一 **IC-Light / default** 入口，配置在 `configs/ic_light/default/config.yaml`。原图一张自动调用 fc；原图与背景两张自动调用 fbc。旧 fc/fbc 类和配置继续用于历史 API 兼容，不在模型下拉框显示。切换后端先关闭旧模型进程，避免两套模型同时常驻显存。

## 两种任务与 Benchmark

| 任务 | 输入 | Benchmark | 数量 |
| --- | --- | --- | --- |
| 单图重打光 `Relighting` | 一张原图＋文本，可选方向 | `ic_light_direction_showcase` | 8 |
| 背景重打光 `BackgroundRelighting` | 原图、目标背景，按此顺序 | `ic_light_background_showcase` | 8 |

无背景实验包括一个人物和一个无人咖啡馆，各自固定原图，使用左、右、上、下四种白光。方向选项是渐变初始化偏好，结合英文提示生效，不是三维坐标。背景实验包括另一个人物与另一个无人储物室，共用四张不同背景；背景输入决定光照，统一入口强制使用 `Use Background Image`，页面不显示方向控件。

旧官方演示、MIT/WildRelight 定性集及方向／颜色／强度专项集合已按用户要求从可选列表撤下，各目录的 `.retired` 标记控制可见性；原始素材、旧 manifest 和历史结果保留。恢复可见性需要明确移除相应标记。

## 已执行的周报实验

2026-11-19：两套 Benchmark 各8张，全部生成成功。物理GPU0运行四方向，GPU2运行四背景。固定seed=12345、25 steps、highres_scale=1。人物采用官方前景提取；室内明确 `remove_background: false`，保留整图作为条件。fbc可能改变室内结构和输入背景，结果均保留展示。

[IC-Light 周报画板](http://127.0.0.1:7861/canvas#0c95f1699b154c788e39ea8056aa04c9) 包含四行结果、原图及四张背景条件。

模型使用独立 `relight` 环境，平台使用 `diffusers` 环境。图像与实际模型、权重、GPU和参数保存在 `output/gen/ic_light/`。首次调用某一后端时会加载模型，因此首次样本的生成计时包含该后端加载，不用于声称纯模型速度。

构造、运行与核验脚本位于 `/home/yankai/work/projects/relighting/src/IC-Light/eval/`。完整证据：`/home/yankai/work/projects/relighting/logs/weekly-showcase-20261119-01/final-audit.json`。这些是无精确GT的展示实验，不计算GT重建指标。
