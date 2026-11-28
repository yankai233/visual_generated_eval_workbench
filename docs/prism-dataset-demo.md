# PrismLayers 数据集查看器

主页面右上角「查看数据集」进入 `/static/dataset-demo.html`；新服务实例也提供 `/datasets`。

当前数据：`/home/yankai/work/projects/canvas_instruction/dataset/test/v2`，20 个场景、126 条编辑方案（87 自动验收通过、22 视觉未通过、17 图层审核拦截）。质量页可筛选来源、任务、状态并搜索；显示精确重建的涂鸦输入、当前模式的外部文本、GT 和图层审核依据。未通过图明确标注为候选目标图；被拦截方案不提供无效 GT。

三种模式分别为 `canvas_only`、`scribble_text`、`canvas_text`。无外部文本时页面明确说明输入只在图中。GT 使用固定的 Python / Pillow 环境重建，显示前核验像素哈希，移动对象最后合成到前景。

## 图层演示

PrismLayersPro 标签页默认展示官网同编号 `000016451`，使用本地原始数据。下拉框包含本轮 10 个 Pro 场景，搜索框可按 ID 查询全部 20,046 个 Pro 样本（每次展示前 50 个匹配项）。

- 拖动移动；方向键微调，Shift + 方向键移动 10 像素。
- Shift 点击图层列表或画布多选；统一位移并保持选中成员的相对层序，移动后置顶。
- 显隐、坐标、等比缩放、旋转、置顶/置底、撤销和重置。
- 下载当前画布到浏览器，服务器不写回图层或新增训练 GT。

原始图层可以包含附着物或污染。仅本轮审核过的样本显示已有审核结论，其余原始 Pro 样本不声称已通过质量审核。手动浏览器合成用于交互演示，不替代规范环境下的训练 GT。

## 启动

渲染必须使用 bagel 环境的 Pillow 10.4.0；平台自身的 diffusers 环境不可直接重建 v2。

```bash
tmux new-session -d -s prism_dataset_demo \
  'bash /home/yankai/work/projects/canvas_instruction/src/vibeedit/scripts/start_prism_demo.sh'
```

已有服务则不要重复启动。当前持久服务由 `canvas_instruction/logs/prism-demo-20261113/run-server.sh` 包装，日志和 PID 位于同目录。

`src/web/datasets.py` 通过 `PRISM_DATASET_DEMO_URL`（默认 `http://127.0.0.1:8777`）代理只读 API。由于当前 7861 服务有正在运行的生成任务，本次没有重启它：HTML 和主导航即时生效，页面在同源 API 尚不可用时回退到同主机 8777 端口。后续正常重启平台后会自动使用同源代理。SSH 方式当前应同时转发 7861 和 8777。

直接入口：`http://10.162.53.239:8777/`。平台入口：`http://10.162.53.239:7861/static/dataset-demo.html`。

## 耗时统计

结果在 `canvas_instruction/dataset/test/v2/demo_timings.json`，页面支持逐条查询、任务/状态筛选、排序及下载 JSON。

109 条可重建记录各 2 次，17 条拦截记录不生成。测量没有应用层图片缓存，操作系统文件缓存未清空，机器与已有 CPU 生成任务共享。每条取两次算术均值，再计算总体均值/P50/P95。

| 字段 | 含义 |
| --- | --- |
| `compose_ms` | 源图、目标图和对象 mask 的单独合成测量 |
| `bundle_ms` | 完整按需重建：已包含合成、涂鸦及像素检查 |
| `png_encode_ms` | 将涂鸦输入和 GT 编码为 PNG 到内存 |
| `input_gt_ms` | `bundle_ms + png_encode_ms`，不包括网络和浏览器显示 |
| `historical_attribute` | v1 的 Qwen 调用及 PNG 保存实测；选中尝试、累计重试分别列出；可能包含首次加载 |
| `scenes` | v2 场景共享图层审核、批次视觉审核调用耗时，未分摊给单条编辑 |
| `construction_seconds` | 历史完整构造的逐条墙钟耗时未记录，保持 null |

合成列与完整重建列不能相加；Qwen 没有在本次计时中重新推理。v1 日志只在生成统计 JSON 时读取，查看器运行不依赖 v1。

总体：合成均值 326.98 ms；完整重建均值 442.06 ms；输入 + GT PNG 均值 1236.98 ms，P50 1323.55 ms，P95 1509.69 ms。此为该机器上的 recipe 重建速度，不是整个数据构造 pipeline 的端到端性能。

复测命令（按运行任务规范放入独立 tmux）：

```bash
cd /home/yankai/work/projects/canvas_instruction
PYTHONPATH=src/vibeedit/data /home/yankai/miniconda3/envs/bagel/bin/python \
  src/vibeedit/eval/prism_demo_timing.py --root dataset/test/v2 \
  --historical-root dataset/test/v1 --repeats 2
```

## 验证与存储

- 109 条重建的像素哈希逐次核对，原有 16 个属性 PNG 保持不变；没有新增派生图像。
- 规范环境回归：`python -m unittest discover -s src/vibeedit/data/tests -p 'test_prism*.py'`。
- 平台路由：`pytest tests/test_dataset_routes.py`。
- 浏览器：`WORKBENCH_BROWSER_URL=http://127.0.0.1:7861 pytest tests/test_dataset_demo_browser.py`。本机 Chromium 依赖使用 `LD_LIBRARY_PATH=/tmp/chrome-libs/usr/lib/x86_64-linux-gnu`。
- 只允许已识别场景中声明的图像，拒绝任意路径和越界符号链接；最多缓存 6 组编码预览，图片不落盘。

## 2026-11-13 文字布局更新

已切换到 `near_circle_v1`：图上文字靠近对应圈选，109条可重建记录均在圈外且不覆盖圈线/箭头。新字段 `instruction.canvas_note_layout` 可追踪bbox、字号和行。保留原源图/GT的审核结论，新文字布局未另跑VLM。当前8777服务tmux为 `prism_dataset_demo_near_circle`，启动/日志目录为 `canvas_instruction/logs/prism-near-circle-20261113`；8776查看器也已刷新。本文前面的首次计时数值是旧布局历史结果，当前实测以页面与 `demo_timings.json` 的布局版本和时间戳为准。
