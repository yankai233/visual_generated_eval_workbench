# Canvas 自由对比模块交接

用户要求在测评平台新增 Canvas：类似 n×m 表格，但行列无固定语义，不同行格子数可以不同，每格可放任意输入、输出或其他内容。已有结果对比仍按方法自动对齐；新模块独立路由 /canvas，与涂鸦编辑器也独立。

实现分为 src/tools/canvas_store.py（Pydantic 校验、文件锁、atomic_json、revision 冲突）、src/web/canvas_board.py（布局 CRUD 和结果/输入/benchmark 图片库）、static/canvas-board.js / .css 和 templates/canvas-board.html（不等长行、拖动、复制、撤销、文字、上传、自动保存及本地草稿）。导航接入工作台、结果对比、扩图对比。布局存 output/canvas，引用原图 URL，不重写原结果。多个配置/消融与批次从真实 ResultCatalog 查询，所有输出版本保留可选，不只取 latest。

已完成：后端 9 项新测试、浏览器 1 项完整操作测试通过；已有 comparison 9 项测试也通过。浏览器测试使用隔离存储，不写用户画布。覆盖输入/消融输出/另一个方法输出混排、不同长度行、跨行拖动、文字、上传、撤销、保存/刷新和冲突另存为。

当前阶段：已完成部署。确认无活动任务后优雅停止旧 PID 2424793，当前平台 PID 2432642，HTTP 7861。新服务脚本 logs/canvas-board-20261119-01/serve.sh，用 diffusers Python 在 tmux canvas-board-20261119-01 运行。日志、server.pid、server.started、server.ended、server.exit 在同目录。未执行 GPU 推理。

实际平台验收：/、/canvas、/compare、/outpainting-compare 均 HTTP 200；创建了“自由排版示例 · 输入与输出”，ID 0ad93bf616c141168fb95e1bf65a6a02，第一行 2 格、第二行 4 格，引用现有 IC-Light 结果中的 5 张真实文件与 1 段文字。浏览器验证全部图片解码成功、桌面/手机无页面溢出、无 JS 错误。示例没有新生成图像，不将不同输入的两行解释为同样本方法对比。证据 logs/canvas-board-20261119-01/verification.json、canvas-desktop.png、canvas-mobile.png。

最后一次浏览器回归还验证了多图上传追加到选中格子所在行，以及保存冲突另存副本后可以重新打开服务器原版本。全部新增 10 项测试通过；比较模块后端回归 9 项通过。无剩余部署事项，平台进程继续运行。

任务记录：/home/yankai/agent/run_task_manager/Complete/canvas-board-20261119-01.md。恢复时先检查 7861 端口与 PID，避免重复启动；对话结束后无持续监控。使用说明 docs/canvas-board.md。仓库已有大量其他任务改动，本次不提交或重置无关内容。
