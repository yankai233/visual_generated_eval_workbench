# Visual Generation Evaluation Workbench

图像生成可视化评测台，支持多模型运行、Benchmark 批量生成和结果对比。

## 功能

- 支持文生图、图像编辑、多参考图生成和扩图。
- 支持画布引导的多对象编辑：内置 5 例 Benchmark，可手动圈选、绘制箭头、画笔和文字，并导入导出标注。
- IC-Light 统一入口按输入自动选择 fc/fbc；单图四方向与背景条件实验使用两个独立 Benchmark。旧专项集合已撤下，保留历史素材和结果。[使用说明](docs/ic-light.md)。
- `canvas_instruction_edit` 收录 27 个 VibeEdit 展示示例与 VibeBench Level 1 的 400 个单任务样本，支持查看标注输入、原图和官网参考结果。
- 接入 Qwen、FLUX、UNO、ProOut、BlueOut、PQDiff 等 Pipeline。
- 多 GPU 调度，查看进度，暂停、继续或取消任务。
- 按样本对比生成结果，查看 GPU 状态及「模型 × Benchmark」平均耗时表。
- 「查看数据集」展示 PrismLayers v2 的涂鸦输入、文本和 GT，支持 Pro 图层手动编辑及逐样本重建耗时；[启动与统计口径](docs/prism-dataset-demo.md)。

## 安装与启动

需要 Python 3.10+；实际模型所需的 PyTorch、Diffusers 或独立环境需另行安装。

```bash
git clone git@github.com:yankai233/visual_generated_eval_workbench.git
cd visual_generated_eval_workbench
python -m pip install -e .
python -m src.main --server-name 0.0.0.0 --server-port 7861
```

浏览器打开 `http://<服务器IP>:7861`。服务未配置登录鉴权，请在可信网络使用。

## 使用

1. 修改 `configs/{pipeline}/default/config.yaml` 中的模型、环境和外部仓库路径；首次体验可选择无需权重的 **Demo Pipeline**。
2. 在页面选择模型，填写自定义输入或选择 Benchmark，分配 GPU 后开始生成。
3. 点击「结果对比」查看图像，点击「耗时统计」查看平均生成耗时，缺失数据显示 `-`。

FLUX.3 Image Klein 的本地权重放在 `/home/yankai/work/data/models/basemodel/Gen/FLUX3/`，默认配置启用相邻的官方 `flux-3-image-klein-pup` 提示词扩写模型，实际扩写提示词保存在结果的 `metadata.expanded_prompt`。`canvas_multi_object_v1` 测试原图与画布标注双图输入；补充的 `canvas_multi_object_flux3_boxes_v1` 使用单张原图和人工显式源框/目标框，测试模型的框布局控制，两者输入协议不同。显式框通过样本的 `extra.flux3_boxes` 提交，格式为 `[top, left, bottom, right]`、坐标范围 `[0, 1]`。

## 目录

| 路径 | 内容 |
| --- | --- |
| `src/pipelines/` | 模型接入代码，可参考 `demo/` 新增 Pipeline |
| `configs/` | 模型配置 |
| `assets/GenBench/` | Benchmark 数据与示例 |
| `src/web/` | 前端与 API |
| `output/gen/` | 生成图像、请求参数与运行记录 |
| `tests/` | 测试 |

模型权重、运行输出、日志和密钥不包含在仓库中。扩图功能还需配置外部方法与数据路径。

VibeEdit / VibeBench 和自动重打光等大体积评测数据需单独准备，并放入 `assets/GenBench/` 对应的子目录。依赖这些数据的集成测试也需要本地数据。

## Canvas 自由排版

顶部导航的 **Canvas**（`/canvas`）支持自由组合输入图、输出图、不同配置/批次与文字；各行格子数独立，支持跨行拖动、上传、撤销和自动保存。详见 [Canvas 使用说明](docs/canvas-board.md)。
