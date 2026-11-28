# Relight 结果对比任务归并

用户要求结果对比与 benchmark 选择保持相同层级：一个 Relight 任务，下面包含 IC-Light 的六套测试集，以及光照方向、颜色、强度。实现为 ResultCatalog 的虚拟来源 task:relight，按 Relighting/BackgroundRelighting 任务类型或已登记的九个数据集识别，也包含自定义重打光。数据文件和原 source/case_id 不变，跨数据集同名 ID 不错误合并；保留 benchmark 旧 API 查询及逐数据集耗时统计。自定义非重打光仍在 users。

代码：src/data/relight_groups.py、result_catalog.py、src/web/comparison.py、static/compare.js、templates/compare.html。页面显示任务、子集、测试集三级选择，默认显示最多八个方法列，缺失结果为空。只有实际有结果的子集会出现在结果筛选列表中；选择样本接口接受相同筛选条件。

验证：tests/test_comparison.py 已通过 9 项；浏览器回归覆盖普通对比与 Relight 的跨方法对齐、子集切换、样本筛选、刷新和窄屏。部署前检查 /api/bootstrap，无活动作业才停止旧 PID 2395530。旧 wrapper 为 logs/livelight-cuda0-debug-20261119-01/serve.sh。

当前阶段：已完成。9 项后端测试、2 项浏览器测试通过；实际平台验证 Relight 19 个样本、3 个方法列，IC-Light 6、方向 7、自定义 1，筛选正确且无浏览器错误。证据为 logs/relight-comparison-20261119-01/verification.json 与 output/relighting-integration/platform-relight-comparison.png。旧服务优雅退出，wrapper 记录退出码 143；新 PID 2424793，tmux relight-comparison-20261119-01，运行 bash logs/relight-comparison-20261119-01/serve.sh。日志、PID、起止时间和退出码在同目录。环境为 /home/yankai/miniconda3/envs/diffusers/bin/python，HTTP 7861，不启动 GPU 生成。

任务记录：/home/yankai/agent/run_task_manager/Complete/relight-comparison-20261119-01.md。部署任务完成，平台服务继续运行。后续如服务停止，先确认端口和真实进程，避免重复启动。当前对话结束后无持续值守。
