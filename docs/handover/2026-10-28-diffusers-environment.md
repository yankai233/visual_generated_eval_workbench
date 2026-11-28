# 工作台理解与 diffusers 环境交接

## 背景、目标与范围

用户要求理解 `/home/yankai/work/projects/visual_generated_eval_workbench/`，创建名为 `diffusers` 的 Conda 环境运行项目。交接文档位置经用户确认，为项目 `docs/handover/`。

完成标准：独立环境、工作台依赖与主要 Diffusers 依赖安装成功；服务启动；现有测试与 Demo 生成流程验证。真实模型的权重下载、UNO/扩图专用环境迁移和大规模 GPU 评测不在本次准备任务内。

## 项目结构与执行机制

- `src/main.py` 启动 Uvicorn，`src/web/server.py` 提供 FastAPI API 和静态 HTML/JS 界面，无前端构建步骤。
- `src/data/benchmark_loader.py` 将 Benchmark 的 JSON/JSONL/样本目录统一为 `SampleModel`；也支持页面自定义输入和上传参考图。
- `src/pipelines/registry.py` 自动扫描子包的 `PIPELINE_CLASS`。统一接口是 `from_pretrained(config, device)` 和返回 `GenerationResult` 的调用方法，包含进度回调与暂停/取消控制。
- Qwen、FLUX 通过 `DiffusersPipelineAdapter` 加载。FLUX.3 使用 ModularPipeline；Qwen Turbo 使用模型自带 sigma 计划确定实际步数。
- UNO、ProOut、BlueOut、PQDiff 通过常驻子进程和 JSON 行协议调用外部 Python 环境，需要独立仓库、权重和配置路径。
- `JobManager` 使用 multiprocessing spawn；按指定 GPU 分配样本，每个设备使用锁串行执行，同一 worker 可复用相同模型配置。worker 设置 `CUDA_VISIBLE_DEVICES`，物理卡映射为进程内 `cuda:0`；Demo 可使用 CPU。
- 进度通过消息队列汇总，并通过 SSE 返回页面。任务状态保存在 `output/gen/.jobs/`；服务重启时，未完成任务标记 interrupted，不会自动恢复推理。
- 生成图像、请求参数、配置与结果存入 `output/gen/<pipeline>/<benchmark>/<sample>-<timestamp>/`。对比页面按样本身份组织结果，区分总耗时与生成耗时，支持模型 × Benchmark 平均耗时查看。

## 环境与决策

环境：`/home/yankai/miniconda3/envs/diffusers`，Python 3.11。
PyTorch 选用 2.7.1 的 CUDA 11.8 构建及对应 torchvision 0.22.1；机器驱动为 535.161.08，已有 pytorch 环境也使用此 PyTorch 构建。Diffusers 0.42.1 和 Transformers 5.17.0 满足本仓库声明的最低版本。

可在项目根目录使用 `conda env create -f environment.yml` 重建环境；已有同名环境时不要重复创建。完整安装版本在任务产物目录的 `requirements.freeze.txt`，生成后可用于核对。

当前真实模型配置引用 `/home/xianxiaole/...`，本机没有这些路径。安装 Python 包不代表模型已就绪；后续需修改 `configs/<pipeline>/default/config.yaml`。UNO 和扩图还需要原方法仓库及专用解释器。扩图数据目录由 `src/utils/paths.py` 根据相邻项目位置计算，也需核对。

## 当前进度

本次环境搭建与启动验收已完成（2026-10-28 11:22，Asia/Shanghai）。

- Python 3.11.18；PyTorch 2.7.1+cu118；torchvision 0.22.1+cu118；Diffusers 0.42.1；Transformers 5.17.0；Accelerate 1.15.0。
- `pip check` 通过。完整依赖安装后 pytest：87 passed、10 skipped、1 warning，6.00 秒；跳过的是未启用的浏览器测试，警告是 Starlette 对 httpx TestClient 的弃用提示。
- 五个实际类导入通过：FluxPipeline、QwenImageEditPlusPipeline、QwenImage21Pipeline、ModularPipeline、ComponentsManager。
- PyTorch 检测 CUDA 可用，识别 4 张 GPU；未运行真实模型推理或 GPU 算子压力测试。
- 服务注册 11 个 Pipeline 和 7 个 Benchmark，无 Pipeline 扫描错误。最终 bootstrap 中无缺失的声明依赖；非 Demo 配置仍缺模型权重、外部仓库或解释器。
- 首页、结果对比页、工具页、GPU API、对比目录接口验证通过。服务器本机访问 127.0.0.1、10.162.53.239、192.18.32.225 的 7861 端口均返回 HTTP 200；其他客户端的网络可达性未测试。
- Demo job `a091e2cedbdb`：3/3 成功，生成 PNG 全部可解析，保存请求、配置和结果。运行使用 CPU。
- 服务 PID 1536260，由 tmux `visual-generation-workbench` 托管，工作台地址 http://10.162.53.239:7861 。会话退出聊天后仍保留，但没有自动值守或开机自启。

后续按实际需要补齐真实模型路径即可；本次环境与工作台启动目标已达成。

## 运行与恢复

工作目录：`/home/yankai/work/projects/visual_generated_eval_workbench`。

```bash
conda activate diffusers
cd /home/yankai/work/projects/visual_generated_eval_workbench
python -m src.main --server-name 0.0.0.0 --server-port 7861
```

tmux 服务会话：`visual-generation-workbench`。启动前检查 7861 端口与会话，避免重复启动。服务无全局登录鉴权，应遵循 README 的可信网络使用要求。

本次验证采用 CPU Demo，不预留 GPU，不影响已有训练作业。主 agent 在当前对话中跟踪安装和验证；交付后的常驻服务无自动值守或自动重启保证。

## 关键记录

- 任务记录：`/home/yankai/agent/run_task_manager/Complete/visual-workbench-diffusers-20261028.md`。
- 安装、服务与验证脚本和日志：`/home/yankai/agent/run_task_manager/artifacts/visual-workbench-diffusers-20261028/`。
- `create-env.exit`、`install.exit`、`validate.exit` 记录各有限阶段真实退出码；服务运行中不会产生本次 `server.exit`。
- 初始 Git 提交：`3113a96`；开始时工作树干净。本次仅添加环境文件和交接文档，运行产物在忽略目录。

后续接手第一步：检查 `tmux has-session -t visual-generation-workbench` 和 `curl http://127.0.0.1:7861/api/bootstrap`，确认服务状态。若需要真实模型，先补齐对应 YAML 的模型/仓库/解释器路径，再通过页面配置状态确认就绪。

查看服务：`tmux attach -t visual-generation-workbench`；Ctrl-B 后按 D 可脱离而保持运行。需要停止时，可对已核实身份的服务 PID 发送 SIGTERM。重启前确保原进程退出，再运行：

```bash
tmux new-session -d -s visual-generation-workbench 'bash /home/yankai/agent/run_task_manager/artifacts/visual-workbench-diffusers-20261028/server.sh'
```

重新执行时应使用新的日志/退出码文件或归档旧文件，避免误读上次状态。

## 本次 Demo 产物

- `/home/yankai/work/projects/visual_generated_eval_workbench/output/gen/demo/demo/demo-001-20261028T112140_311337+0800/generated.png`
- `/home/yankai/work/projects/visual_generated_eval_workbench/output/gen/demo/demo/demo-002-20261028T112140_311337+0800/generated.png`
- `/home/yankai/work/projects/visual_generated_eval_workbench/output/gen/demo/demo/demo-003-20261028T112140_311337+0800/generated.png`
