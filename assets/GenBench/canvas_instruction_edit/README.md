# canvas_instruction_edit

涂鸦 / 画布指令图像编辑 Benchmark，共 **427** 个样本。

| 来源 | 范围 | 数量 |
| --- | --- | ---: |
| VibeEdit | 论文及官网首页、Examples 画廊去重后的展示案例 | 27 |
| VibeBench Level 1 | Addition / Removal / Replacement / Translation | 每类 100，共 400 |

按用户确认，排除 Level 1 的 150 个 Multi-Tasks 组合样本，以及全部 Level 2、Level 3。

## 任务与输入

VibeEdit 的圈选、涂抹、箭头和短文字共同表达“改哪里、如何改”，输出需要完成指定编辑、移除标注、保持无关区域。论文方法基于 Qwen-Image-Edit，将干净源图和画布层分别编码，结合区域加权 SFT 与 rubric 引导的强化学习。这里导入的是公开展示案例，并非接入 VibeEdit 模型或完整的 419 例评测集。

- **VibeEdit**：使用官网原始 `canvas.webp` 作为唯一模型输入；外部 prompt 仅为通用的“遵从图中的画布指令进行编辑”，不加入网页对结果的描述。27 例涵盖添加、删除、替换、属性修改和移动。保留 24 例画廊及首页独有的 chair 案例，并补齐论文 Figure 6 的 food、dessert 两例（素材同样取自固定版本的官网仓库）。
- **VibeBench**：将 `Common_Corpus` 原图与 RGBA 标注层叠加，采用官方 `gpt.py` 的预处理顺序（标注层对齐原图、alpha 合成、转 RGB、最长边限制 1500），保留官方 `text_prompt.input_prompt`，中英文切换均使用原始英文内容。
- 平台中使用现有 `TI2I` 单图编辑协议。`input_images` 始终只包含标注输入图。未伪造缺失的干净原图或可编辑矢量标注。
- `extra.preview_images` 仅用于浏览：VibeEdit 官网结果明确标为“展示参考，非 GT”；VibeBench 原图仅供查看。它们不会加入模型的 `input_images`。chair 另保留官网的干净原图，原图与标注图尺寸略有差异，未经修改。
- `has_ground_truth=false`：官网模型结果不是人工目标 GT；VibeBench 的目标图字段为空。

## 来源与复现

- [VibeEdit 官网](https://zhaojingjing713.github.io/VibeEdit/)，固定仓库提交 `4e8224f12c89fc4d08c7b2c14e527b5f386f108b`。
- [VIBE 官方数据集](https://huggingface.co/datasets/VIBE-Benchmark/VIBE-Benchmark)、[官方代码](https://github.com/hwanyu112/VIBE-Benchmark)。VIBE 数据集按其原始条款仅供学术研究，遵守 CC BY-NC 3.0 及上游说明。
- 本地论文：`/home/yankai/work/projects/canvas_instruction/docs/paper/VibeEdit.pdf`、`VibeBench.pdf`（Level 1 定义见第 3 页）。
- 本地数据源：`/home/yankai/work/projects/canvas_instruction/assets/benchmark/vibe_bench/data`。

在评测平台项目根目录执行：

```bash
/home/yankai/miniconda3/envs/diffusers/bin/python scripts/build_canvas_instruction_benchmark.py
```

可用 `--vibe-root` 指定本地 VIBE 数据根目录、`--destination` 指定输出目录。导入脚本使用固定的四类白名单并校验每类 100 条；全部成功后才发布 manifest。所有图片复制到本目录，可独立加载；不依赖指向外部的软链接。保留上游 manifest、网页示例定义、源图和标注层，并在每条记录中保存来源、原始 ID、文件路径和 SHA-256。

## 页面使用

在 Benchmark 中选择 `canvas_instruction_edit`，点击“筛选样本”会在当前标签页进入独立全屏筛选页。筛选样本时可搜索 `vibeedit`、`vibebench`、`Addition` / `Removal` / `Replacement` / `Translation` 或中文任务名。缩略图和大图标签区分模型输入、原图和官网结果。

“参考情况”支持全部、包含参考 GT / 结果、不含参考 GT / 结果，与关键词和任务类型组合使用。本数据集中“包含”对应有官网参考结果的 27 个 VibeEdit 样本，“不含”对应 400 个 VibeBench 样本；原图不计作参考结果。筛选仅改变展示范围，若只想运行这 27 例，先在全部样本下“清空”，再选择“包含参考 GT / 结果”并“全选 → 应用并返回”。

独立筛选页支持浏览器返回/前进；刷新页面保留筛选条件与未应用的勾选。点击“应用并返回”才更新对应模型工作区，点击“返回工作台”或“取消”不应用草稿。
