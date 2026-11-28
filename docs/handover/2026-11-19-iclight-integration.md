# IC-Light 测评平台接入

## 后续界面调整：IC-Light 子集分组

最新调整：用户进一步要求所有 relight benchmark 合并，IC-Light 作为其子集。现在顶层入口为 Relight（159）：第一级下拉框为 IC-Light（99）、光照方向（24）、光照颜色（18）、光照强度（18）；IC-Light 下显示第二级六套测试集。切换第一级会清除不适用的第二级过滤，刷新保留两级过滤与草稿。旧 ic_light 筛选页路由兼容映射到 Relight / IC-Light。原有九个数据集名称与样本 ID 用于保存和提交。下面的单独 IC-Light 入口描述为上一版实现。

用户要求六套 IC-Light benchmark 放到同一个入口。工作台现在显示单个 IC-Light（99 个样本）；筛选页新增子集下拉框与“仅选当前筛选结果”。实现位于 benchmark-picker.js / benchmark-samples-page.js，分组仅用于界面，提交和保存会话仍使用原来的六个数据集名称与样本 ID，保留历史结果关联。界面内部用数据集名称加样本 ID 防止重名。原始数据与 GPU 推理代码未变。

验证使用 tests/test_iclight_group_browser.py（真实本地 99 条数据，拦截生成请求），覆盖六个子集数量、组合筛选、选择替换/追加、刷新恢复、原有会话迁移、原始 ID 提交和移动端宽度；同时回归 benchmark picker 与 relighting browser 测试。页面及静态模块由现有服务直接读取，刷新页面即可使用，无需重启 GPU 服务。

## 目标与背景

用户要求把 relighting 项目的 IC-Light 加入测评平台，使用方法自带样例，并补充真实拍摄图像 benchmark。当前平台为 /home/yankai/work/projects/visual_generated_eval_workbench，主服务 7861。IC-Light 独立 fc/fbc UI 分别占用 7860/7862。

## 方案

新增 Relighting 和 BackgroundRelighting 两种任务，前者恰好一张输入，后者严格按前景、背景顺序输入两张图。新增 ic_light_fc/ic_light_fbc Pipeline，使用已有 ExternalOutpaintingPipeline 的 JSON 子进程传输，在 relight 环境执行 IC-Light；平台主体 diffusers 环境不混装旧依赖。基模型、offset 权重和前景分割模型复用现有路径。运行结果由平台正常 JobManager 写入 output/gen。

新文件：src/pipelines/ic_light_adapter.py、ic_light_bridge.py、ic_light_fc/、ic_light_fbc/、configs/ic_light_*/default/config.yaml；UI/schema 仅增加相关任务、输入顺序提示和 fc 光照偏好。

## Benchmark

构造脚本 scripts/build_relighting_benchmarks.py。官方 fc 16/fbc 5 个演示案例，保留提示词、种子、基础尺寸、光照来源，平台倍率 1.0。上游生成结果只展示，不充当实拍 GT 或模型输入。

真实源：MIT Multi-Illumination（CC BY，固定 SDK commit a85aa9253065ff836ea97ba1a04b14259a06b3e0，官方 everett test split）；WildRelight（CC BY 4.0，HF revision 90ab579145da9f3ea998d706c8defd0d4b87641f，六个手选物体场景）。方向编辑指令及跨场景 fg/bg 配对为本地构造的定性评测，不声称复现原论文定量协议。原始 EXR 保存并校验，RGB 预览记录色调映射。原始下载存 relighting/dataset/real_relighting_sources，平台 assets/GenBench 内为自包含图片副本。

完整场景测试调用原有 process()，关闭前景抠图；该推理设置在每个样本 extra.ic_light.remove_background=false 和运行 metadata 中明确记录。官方示例和背景合成保持原前景分割流程。

## 当前状态与计划

2026-11-19 20:42 +08:00：已完成接入、全部数据构造及验证。平台 7861 已显示两个 IC-Light 模型和六个集合，共 99 条样本。

任务记录：/home/yankai/agent/run_task_manager/Complete/iclight-workbench-20261119.md。
日志：/home/yankai/work/projects/visual_generated_eval_workbench/logs/iclight-integration-20261119/。

## 最终数据与验证

官方 fc 16 条、官方 fbc 5 条、MIT 12 场景×3指令=36 条、WildRelight 6 场景×3指令=18 条、真实物体＋真实背景 12 条、真实人像＋真实背景 12 条。最后一套使用 NASA Eileen Collins 与 U.S. Navy / James S. Davis 拍摄的 Grace Hopper 公共领域照片，每人配六个 MIT 背景；这是两个人物的 12 组配对，不是 12 位人物。相关来源和分发版本见 docs/ic-light.md 与各 manifest。

数据全部下载完成。MIT 通过 HTTP Range 读取原 ZIP 的指定 JPG 成员，ZIP CRC 和图像解码通过；WildRelight 12 个 EXR 均匹配官方 LFS SHA256，转换出的 RGB 已检查。六套集合全部通过图片解码、SHA256、输入数量/顺序、展示参考不进入生成输入、API 返回与文件可访问检查。

自动验证：30 项相关 Python 测试通过；1 项 Playwright 浏览器测试通过，覆盖模型选择、任务类型、前景/背景顺序、以第一张图确定尺寸、光照方向选项和官方参考图查看。浏览器使用已有 LD_LIBRARY_PATH=/tmp/chrome-libs/usr/lib/x86_64-linux-gnu；首轮缺库失败保留，修复环境后的 browser-attempt2.log 通过。

实际平台推理：每套集合抽一例，共六次生成均 completed，物理 GPU 0 → cuda:0，通过正常 JobManager 和独立 relight 环境执行。job IDs：d79495d499f4、24301e4cc3b9、c6bf31ec2654、1efda206856c、f30436db18e6、f3880f247a90。记录实际 prompt、前景处理模式、checkpoint、光照参数、输出尺寸和去噪更新次数。核对代表性图像；这不是 99 例全量指标评测，也不是原论文定量复现。

汇总证据：output/relighting-integration/verification-summary.json；资产检查 asset-audit.json；生成记录 gpu-verification.json、gpu-portraits-verification.json、gpu-real-verification.json。各图像与运行记录位于正常 output/gen/ic_light_fc 和 output/gen/ic_light_fbc 目录。

## 运行状态与恢复

平台由并行的 LiveLight 接入工作更新了服务，当前 Pipeline 已可见，未为本任务重启正在执行其他任务的平台。独立 fc 曾临时结束以释放显存；已于 20:37:49 恢复到同一 7860 端口，PID 2391113，tmux iclight-webui-20261119-fc-01；新日志在 relighting/logs/iclight-webui-20261119-fc-restore-01。独立 fbc 7862 仍正常。三个端口最终 HTTP 检查均为 200。

数据构建与验证进程均已退出，临时推理 worker 已释放资源。启动检查后没有后台 agent 值守。原独立 UI 的长期服务仍由各自任务记录管理。

首次串行下载较慢，改为 ZIP Range 和分块续传后成功。前两次构建的退出码 143 为主动切换下载策略；首轮 GPU 检查已完成前三例，但等待剩余数据超时，随后以单独验证运行补全剩余集合，所有模型生成均成功。最终依据是汇总记录，不应把旧等待超时误判成模型错误。

重建全部数据：relight 环境运行 scripts/build_relighting_benchmarks.py，已完成数据会复用缓存。校验：diffusers 环境运行 scripts/audit_relighting_benchmarks.py。需要重新执行生成验证时，先检查 GPU 0 当前资源，再运行 scripts/verify_iclight_integration.py；也可 --benchmarks 指定集合，并用 --report-name 隔离记录。

Windows 如尚未转发平台端口：ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:63114:127.0.0.1:7861 AIGC-yankai，然后打开 http://127.0.0.1:63114。已有平台转发的用户只需刷新原页面。

平台现有大量未提交改动属于原工作，必须保留。重启 7861 前先检查 JobManager 没有运行任务；不要终止其他项目的 GPU 进程。GPU 2/3 其他高优先级任务保留，实际验证需根据当时资源选择。此任务不需要重新训练模型。
