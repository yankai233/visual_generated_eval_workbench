# ic-bench 单图 / ic-light 背景并列入口

用户纠正上一轮理解：不要 Relight 父级，不要将背景作为其子集。最终要求两个并列入口，准确命名为 ic-bench-单图 与 ic-light-背景重打光；方向、颜色等消融均放在单图内。

已实现：benchmark-picker.js 把九个原数据集分成互斥两组。单图 130 = 官方 fc 16 + MIT 36 + WildRelight 18 + 方向 24 + 颜色 18 + 强度 18；背景 29 = 官方 fbc 5 + 真实背景 12 + 人像背景 12。组内保留子集筛选，只有一类时隐藏冗余的第一级下拉框。原始选择按数据集 ID 保存，旧会话可迁移，原 relight/ic_light 筛选路由兼容跳转。原数据、生成参数、历史输出均不移动。

结果目录 ResultCatalog 根据任务/数据集分成 task:ic-bench-single 与 task:ic-light-background，显示同名入口。保留另一个任务新增的 LightGuidedRelighting 类型，归入单图。旧 task:relight API 仍可查询历史合集，但不在目录或 UI 中显示。自定义结果也按任务类型分到对应入口。Canvas 独立，不受改动影响。

测试：test_iclight_group_browser.py、test_comparison.py、test_comparison_browser.py、test_benchmark_picker_browser.py、test_relighting_browser.py 共 16 项通过，覆盖两组计数、筛选、批次提交、保存恢复、旧会话、对比对齐及其他 benchmark 回归。没有执行 GPU 推理。

部署：已完成。检查无活动生成任务后安全重启，PID 2449649。使用 logs/ic-bench-split-20261119-01/serve.sh、diffusers Python、tmux ic-bench-split-20261119-01、端口 7861；日志/PID/起止/退出码在同目录。真实浏览器验收：单图入口 130、背景入口 29，方向 24/颜色 18 在单图内；结果对比单图 17、背景 3，界面无 Relight 父级、无 JS 错误。证据 verification.json 和 entries.png/single.png/background.png/comparison.png 位于运行日志目录。任务记录 /home/yankai/agent/run_task_manager/Complete/ic-bench-split-20261119-01.md。无剩余工作，服务继续运行；对话结束后不持续值守。最新说明 docs/ic-light.md、docs/livelight.md 优先于之前的 Relight 分组交接文档。
