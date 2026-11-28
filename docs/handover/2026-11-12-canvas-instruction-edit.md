# canvas_instruction_edit 接入交接

## 目标与范围
用户要求先理解涂鸦任务，再在生成评测平台加入 canvas_instruction_edit，包含 VibeEdit 展示示例与 VibeBench Level 1。用户进一步确认：只要论文主表的 400 个单任务，不要额外 150 个组合任务，不要 Level 2/3。

## 背景与输入决策
VibeEdit 通过圈选、涂抹、短文字、箭头把局部编辑意图表达在图内；论文方法用干净图和画布层分开编码、区域加权监督训练和 rubric 强化学习。VIBE Level 1 是定位型添加/删除/替换/移动，各 100 例。
平台已有 CanvasEdit 双图且强制矢量标注协议，但公开 VibeEdit 展示集只有标注图和结果（chair 另有干净图），不能伪造缺失输入。本次统一使用现有 TI2I 单图协议：VibeEdit 27 例使用官网标注图加通用指令；VIBE 400 例按官方 gpt.py 合成透明标注与原图、最长边 1500，并原样保留英文指令。没有接入新模型或修改训练代码。
官网输出单独保存为非 GT 展示参考，原图作为只读预览；生成 input_images 始终仅一张标注输入。API 为预览资源单独生成 URL 并检查目录边界，前端支持预览标签，避免官网结果泄漏进生成输入。

## 文件
- scripts/build_canvas_instruction_benchmark.py：固定上游网页提交、导入 27 + 400 条、保存来源与 SHA256、原子发布 manifest。
- assets/GenBench/canvas_instruction_edit/：自包含图片、来源记录、manifest、README。
- src/web/server.py：单独解析 preview_images，不修改 input_images。
- src/web/static/benchmark-picker.js、benchmark-image-viewer.js：带标签的参考预览；app/workspace/index 更新资源版本。
- tests/test_canvas_instruction_benchmark.py、test_canvas_instruction_browser.py：范围、指令、路径、生成输入隔离与浏览器检查。
仓库存在大量本次之前的未提交改动，本次仅在上述接入点上增量修改，未提交 Git。

## 完成与验证
427 例数据已导入：VibeEdit 27（11 属性修改、8 移动、4 添加、3 删除、1 替换），VIBE Level 1 四类各 100。没有组合编辑、Level 2/3。官网画廊 24 例、首页 chair，以及论文 Figure 6 的 food/dessert 两例合计 27。
24 项后端测试与 4 项浏览器测试全部通过；包括完整样本/图片检查、官方 prompt 保留、alpha 合成、预览路径边界、参考结果不进入生成输入、搜索筛选、放大导航、手机尺寸及已有 Benchmark 回归。实际模型推理不在本次任务范围，未运行。
浏览器首次缺少匹配 headless shell 与共享库；已安装 Playwright headless shell v1248，测试设置 LD_LIBRARY_PATH=/tmp/chrome-libs/usr/lib/x86_64-linux-gnu。首次环境失败日志保留，最终结果见 backend-second.exit、browser-second.exit（均为 0）。
正式服务更新前检查所有历史任务均已结束。旧服务停止时原 tmux 会话随之退出，已重新创建同名 visual-generation-workbench 会话启动新版服务。生产 API 确认 427 例，抽查标注图、原图和官网结果 URL 均为 HTTP 200。临时 17861 服务已停止。
无剩余必做事项。后续第一步打开正式平台并刷新，选择 canvas_instruction_edit；需要扩充样本时修改导入脚本且维持当前分级边界。

## 环境与命令
工作目录 /home/yankai/work/projects/visual_generated_eval_workbench；Python /home/yankai/miniconda3/envs/diffusers/bin/python。
导入：python scripts/build_canvas_instruction_benchmark.py。
后端验证：python -m pytest -q tests/test_canvas_instruction_benchmark.py tests/test_benchmark_loader.py tests/test_canvas.py tests/test_web_api.py。
浏览器：LD_LIBRARY_PATH=/tmp/chrome-libs/usr/lib/x86_64-linux-gnu WORKBENCH_BROWSER_URL=http://127.0.0.1:17861 python -m pytest -q tests/test_canvas_instruction_browser.py tests/test_benchmark_image_viewer_browser.py tests/test_benchmark_picker_browser.py。
无需 GPU；没有实际模型推理或费用。
临时验证服务使用 tmux canvas-instruction-check-20261112，端口 17861，已停止。
正式服务：http://10.162.53.239:7861；tmux visual-generation-workbench，PID 3428828。
启动脚本：/home/yankai/work/projects/visual_generated_eval_workbench/logs/canvas-instruction-20261112/serve-production.sh；日志 production.log；退出码 production.exit（服务持续运行期间不存在）。PID 同步到 /home/yankai/work/apps/visual-generated-eval-workbench/server.pid。
恢复：确认端口 7861 无服务且无未完成任务后，tmux new-session -d -s visual-generation-workbench 'bash /home/yankai/work/projects/visual_generated_eval_workbench/logs/canvas-instruction-20261112/serve-production.sh'。如果会话已存在，使用 new-window。交付后保留常驻服务，不承诺自动值守。
日志目录 /home/yankai/work/projects/visual_generated_eval_workbench/logs/canvas-instruction-20261112。
任务记录 /home/yankai/agent/run_task_manager/Complete/canvas-instruction-20261112.md。

## 后续更新：参考 GT / 结果筛选
按用户追加要求，样本筛选栏新增“全部参考情况 / 包含参考 GT / 结果 / 不含参考 GT / 结果”。根据 has_ground_truth=true、reference_output_path 或 target_image_path 判断参考结果存在；不以输入原图或预览图数量判断。当前 canvas_instruction_edit 对应 27 有参考结果、400 无参考结果，保留官网结果非 GT 的原标签。
支持与搜索、任务类型组合，切换条件重置分页；全选/清空沿用仅作用于当前筛选范围的行为，应用后保存选中 ID。小屏工具栏可换行。静态资源版本已更新，刷新页面即生效，无需重启服务。
验证：已有 3 项浏览器回归通过；新增组合筛选、27/400 分组、全选并应用 27 条、重新打开保留选择和手机布局通过。初次新增测试使用 chair 作为唯一搜索词，但它正确匹配了两条椅子样本；改用唯一 ID vibeedit-chair 后通过，产品逻辑未因此调整。
日志：logs/canvas-instruction-20261112/reference-filter-tests.log（F...，3 项既有回归通过）和 reference-filter-recheck.log（新增项通过），后者 exit=0。
运行记录：/home/yankai/agent/run_task_manager/Complete/canvas-reference-filter-20261112.md。

## 后续更新：独立样本筛选页
用户要求点击“筛选样本”跳转到新界面。现使用当前标签页内的独立全屏页面，地址为 `#benchmark-samples?workspace=...&benchmark=...`，工作台保留在内存中，避免丢失其他模型、上传图和未完成运行状态。页面只展示当前工作区对应的 Benchmark。
文件职责：benchmark-picker.js 管理工作台 Benchmark 状态和 hash 导航；新增 benchmark-samples-page.js 复用原筛选/分页/勾选/图片预览逻辑；新增 benchmark-samples-page.css 提供桌面双列与手机单列布局及底部应用栏。index.html 使用独立模板，移除原模态筛选框；应用入口和静态样式资源版本已更新。
通过 history.state 保存当前历史条目的 query/task/reference/page/draftIds，支持刷新及浏览器前进恢复；浏览器返回、取消或返回按钮不写入工作区，只有“应用并返回”更新对应 entry.ids。已有输入协议与参考结果隔离不变。
验证：12 项筛选/预览/画布浏览器测试通过，加 1 项工作区浏览器测试通过，共 13 项。覆盖当前标签页地址变化、工作台隐藏、返回不应用草稿、前进和刷新恢复草稿、应用、不同工作区独立、GT 筛选、手机布局和原有画布编辑。日志 samples-page-tests.log、samples-page-workspace.log，exit 均为 0。git diff --check 和 JS 语法检查通过。无后端逻辑变更，无服务重启。
截图：logs/canvas-instruction-20261112/reference-filter-mobile.png（独立页面手机视图）；logs/ui-benchmark-filter.png（独立页面桌面视图）。
任务记录：/home/yankai/agent/run_task_manager/Complete/benchmark-samples-page-20261112.md。
