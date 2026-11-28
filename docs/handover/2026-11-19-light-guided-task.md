# LiveLight 光源引导任务拆分

用户要求测评台明确区分数值光源引导的重打光与现有 IC-Light 单图重打光。此前 LiveLight 共用 Relighting/TI2I，且新会话可能默认 T2I 导致光源编辑器隐藏。

新增 LightGuidedRelighting，独立下拉入口、单图和64倍数尺寸校验，LiveLight 仅声明该任务；模型选择与旧会话恢复自动切换。保留 IC-Light 原任务，60个无GT数值光照样例迁移标签并更新manifest哈希，历史结果不改写。Relight比较大组保留，任务标签明确区分。

仓库有其他任务的并行未提交修改，尤其 IC-Light 背景benchmark，禁止覆盖。GPU按用户要求固定物理0，现有模型代码、环境、checkpoint不变。

已完成：19项相关检查通过（首轮17项通过，旧服务尚未识别新schema导致2项分组检查失败；重启后2项全部通过）。浏览器新会话和旧T2I/Relighting/TI2I会话均自动显示新入口。60个样例加载成功，IC-Light背景benchmark仍正常。日志目录：/home/yankai/work/projects/visual_generated_eval_workbench/logs/light-guided-task-20261119-01
任务记录：/home/yankai/agent/run_task_manager/Complete/light-guided-task-20261119-01.md

真实浏览器作业 317122bde6aa：物理GPU0，512×512，4步，X=.78/Y=.28/Z=.85，#66AAFF，亮度1.25，成功生成。推理计时6.7346秒（不含模型首次加载）。输入请求task_type=LightGuidedRelighting，光照与模型metadata一致，无JS错误。输出：/home/yankai/work/projects/visual_generated_eval_workbench/output/gen/livelight/users/u-af2fa7df7e49e3865225ce4ae513772256588f2987f39b4b8f9ad54b76268dce-8b5f2503d0b78917-20261119T215911_453149+0800/generated.png。

服务继续在 light-guided-workbench-20261119-01 tmux 上运行，PID 2445397；wrapper为 /home/yankai/work/projects/visual_generated_eval_workbench/logs/light-guided-task-20261119-01/serve.sh。恢复前先检查7861是否已有服务。测试与验证进程均结束，无剩余任务；对话结束后无持续监控。入口截图 task-entry.png；编辑器截图 editor-final.png；manifest.json记录代码与验证结果。
