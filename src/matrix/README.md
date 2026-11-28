# 工作台评估指标

结果对比页的「评估指标」按任务和 Benchmark 版本读取已保存的分数。表格显示该任务启用的指标和最近发布的有分数批次，批次 ID 单独显示。打开弹窗、切换任务和切换版本都只读取结果。

在 `tasks.py` 为对比页的任务 ID（例如 `benchmark:auto_relight_s`）配置指标列表。将同一任务的 Benchmark 各版本逐个加入 `benchmarks`，键是实际数据目录名，第一个版本是默认选项。未配置的任务不会启动计算。

在工作台根目录运行以下命令，复用上一轮重打光评测的结果。

```bash
python -m src.matrix.runner import /home/yankai/work/projects/relighting/output/eval/auto-relight-metrics-20261124 \
  --task benchmark:auto_relight_s --benchmark auto_relight_s
```

要计算新的生成批次，使用现有 `relight-metrics` 环境。可用 `--metrics` 只计算本任务已启用的指定指标。省略它时计算该任务已启用的指标。同一批次按保存的清单恢复，并跳过已有有效分数。

```bash
/home/yankai/miniconda3/envs/relight-metrics/bin/python -m src.matrix.runner evaluate \
  --task benchmark:auto_relight_s --benchmark auto_relight_s \
  --run YOUR_GENERATION_RUN_ID --metrics psnr ssim lpips --device cpu
```

评测程序复用相邻 `relighting/matrics` 的评分实现和模型权重。新批次的默认输入是每条生成记录的一张图、Benchmark 的第一张输入图和 `extra.target_image_path` 标记的目标图。结果按 Benchmark 和生成批次保存在 `output/matrix/<benchmark>/<run>`，分数字段带清单哈希，Hist-M 以比例存储。
