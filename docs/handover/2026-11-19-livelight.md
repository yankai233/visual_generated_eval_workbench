# LiveLight 图像工作台接入交接

更新时间：2026-11-19T20:24:18+08:00
状态：接入与必要验证完成；工作台服务保持运行，验证GPU已释放。

## 背景、目标与范围
用户要求将LiveLight加入可视化评测平台并加入benchmark，并明确选择7861的图像生成评测工作台 /home/yankai/work/projects/visual_generated_eval_workbench。7866的CVNLU Studio未修改。沿用LiveLight名称，内部ID livelight。用户研究只做图像，本接入使用Stage2单图权重，不用temporal checkpoint，不实现讨论中的新损失、遮挡模块或RL。

## 实现
- /home/yankai/work/projects/relighting/src/LiveLight/pipeline/image.py：持久单图Pipeline，复用官方inference_livelight_stage1.py的MPLI、图像预处理、reference attention、DDIM四步与解码。三个方法checkpoint完整匹配。
- /home/yankai/work/projects/visual_generated_eval_workbench/src/pipelines/livelight/pipeline.py：工作台适配器，继承现有持久子进程传输，使用Relighting/TI2I任务类型。
- worker.py：运行于relight环境，PPD和LiveLight各加载一次；深度缓存、模型加载和生成时间分开记录。
- configs/livelight/default/config.yaml：默认4步、CPU Offload，模型与编码器使用已有集中目录。
- 页面方向选择器映射到u/v，数值extra.relighting优先。LiveLight不读取文本prompt，文本只描述测试意图。
- 工作台仓库已有大量无关未提交改动，另一个IC-Light接入同时修改公共schema/UI。本任务只新增自身Pipeline、配置、benchmark、测试和文档，保留其他变更。

## Benchmark与结果
六个公开源图取自本地IC-Light官方样例：全身人像、强明暗人像、植被雕像、纹理玩偶、动物、反光物体。按比例补灰边至512×512，seed42。
- relighting_direction_v1：24例。
- relighting_color_v1：18例。
- relighting_intensity_v1：18例。
各目录provenance/sources.json记录来源revision、源图/处理图哈希与manifest指纹。无配对GT，不是论文正式benchmark；不能将运行成功当质量通过或计算伪造的PSNR/SSIM。
平台作业45c33e87fda2完成12/12例：方向7、颜色3、强度2。剩余48例已注册，未运行。结果在 /home/yankai/work/projects/visual_generated_eval_workbench/output/gen/livelight/，可由 /compare 浏览。

## 验证
- 24项相关CPU测试全部通过，覆盖发现、参数检查、进程复用、benchmark结构与来源哈希。
- 实际持久桥接：左右光源输出MAE42.4975/255；同seed同条件重复MAE0。所有checkpoint加载无missing/unexpected。
- 模型生成使用物理GPU3现有空闲显存，CPU offload；未抢占或停止其他GPU任务。验证结束全部本任务生成进程已退出。
- 浏览器：LiveLight/default可选，方向集24例正常显示，无JS异常。该浏览器检查仅隐藏bootstrap作业列表以解除编辑锁，模型和数据API均为真实。
- 结果对比：真实API与浏览器显示7/3/2行结果，12张图片均HTTP200且512×512，无JS异常。
- 首次浏览器验证缺libatk，改用已有 /tmp/chrome-libs/usr/lib/x86_64-linux-gnu 后通过；未安装或修改共享环境。
- 平台生成本身12/12成功。初次后处理错误地读取作业API未公开的generation_duration_seconds，改为读取单例result.json后通过；原失败日志保留，未重新生成模型结果。

## 计时与复现
工作台单例result.json的generation_duration_seconds排除Pipeline初始化，包含深度预测/缓存和CPU卸载；作业API的duration_seconds包含模型加载，不能用于纯推理延迟。metadata另外记录model_load_seconds、depth_seconds、relight_seconds和depth_cache_hit。
完整manifest：/home/yankai/work/projects/relighting/logs/livelight-workbench-20261119-01/integration-manifest.json，记录代码哈希、官方revision、模型manifest哈希、benchmarks指纹、精确12样例请求。
构建数据：在工作台运行 scripts/build_livelight_benchmarks.py。
测试：python -m pytest tests/test_livelight_pipeline.py tests/test_pipeline_registry.py tests/test_benchmark_loader.py tests/test_multiple_benchmarks.py -q。

## 服务与接手
界面：http://127.0.0.1:7861；结果：http://127.0.0.1:7861/compare。
本次在确认无活跃作业后刷新服务，tmux仍为visual-generation-workbench；启动脚本 /home/yankai/work/projects/visual_generated_eval_workbench/logs/livelight-integration-20261119-01/serve.sh。最新服务PID以 /home/yankai/work/apps/visual-generated-eval-workbench/server.pid 和真实进程为准，其他接入可能后续正常刷新服务。既有LiveLight7864/7865和IC-Light界面未停止。
任务记录：/home/yankai/agent/run_task_manager/Complete/livelight-workbench-20261119-01.md
验证日志：/home/yankai/work/projects/relighting/logs/livelight-workbench-20261119-01
用法：/home/yankai/work/projects/visual_generated_eval_workbench/docs/livelight.md
没有本任务后台agent监控或GPU预留。下一步用户可在平台选择LiveLight/default运行剩余样例；后续若修改模型输入协议，须保留现有benchmark来源与参数记录。
