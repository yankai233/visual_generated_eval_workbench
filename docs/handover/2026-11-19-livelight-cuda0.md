# LiveLight GPU0 运行问题交接

更新时间：2026-11-19T20:41:27+08:00

## 背景与边界
用户称本机57149页面无法运行，指定cuda:0，随后要求重新连接。服务器7861页面/配置正常，57149在执行主机上没有监听，可能为客户端转发端口，不能据此断言用户本机端口失效。已请求Codex重新打开7861。未看到新的LiveLight失败作业；无需修改模型或权重。

## 已复现问题与改动
在真实页面选择LiveLight、Relighting、上传一张图和GPU0、4步，但Prompt留空时，开始按钮禁用且title为“请输入 Prompt”。LiveLight不使用文本，这个校验不合理。
新增BaseGenerationPipeline.requires_prompt（默认true），LiveLight设为false；前端按模型元数据允许空说明，并显示“说明（可选）”。其他文字模型继续要求Prompt。静态资源版本已更新，避免旧JS缓存。

## 当前进度
已完成修复并验证：14项相关测试全部通过；确认无活跃作业后刷新服务，真实浏览器以空Prompt、单图Relighting、4步、512×512、GPU0提交并生成成功。未操作其他GPU任务。

## 关键位置
任务记录：/home/yankai/agent/run_task_manager/Complete/livelight-cuda0-debug-20261119-01.md
日志：/home/yankai/work/projects/relighting/logs/livelight-cuda0-debug-20261119-01
代码：src/pipelines/base.py，src/pipelines/livelight/pipeline.py，src/web/static/workspace.js，src/web/static/app.js，src/web/templates/index.html。
测试：tests/test_livelight_prompt_browser.py，tests/test_livelight_pipeline.py。
浏览器依赖：LD_LIBRARY_PATH=/tmp/chrome-libs/usr/lib/x86_64-linux-gnu；平台Python为/home/yankai/miniconda3/envs/diffusers/bin/python。

## 最终结果与接手
完成时间：2026-11-19T20:45:13+08:00。当前无本任务GPU验证进程或显存预留，平台7861继续运行。
按钮状态与startJob提交原来各有一次强制Prompt校验；现在统一使用promptIsOptional，避免只放开按钮但提交仍报错。基类requires_prompt默认true，只有LiveLight设false；回归确认文字模型仍要求Prompt。
真实作业：686c6790a7a4；physical_gpu_id=0，device=cuda:0，空说明，512×512，4步，生成计时3.943秒（不含模型初次加载）。
输出：/home/yankai/work/projects/visual_generated_eval_workbench/output/gen/livelight/users/u-2ca580dfe9b7b2056a5dc68ce4fceb634b0042b669af4c0ee4ce7d1ef0926d85-8b5f2503d0b78917-20261119T204335_048179+0800/generated.png
本轮校验：tests.exit=0，validation.exit=0，浏览器无JS错误、生成图HTTP200。首次回归抓到第二处startJob校验遗漏，修复后14项全部通过。
用户页面需刷新以载入新元数据和版本化JS；57149可能是客户端转发端口，仅确认执行主机7861服务正常，未冒称直接检查了用户本机57149。已通过open_in_codex请求打开，工具返回queued。
最新服务器脚本：/home/yankai/work/projects/visual_generated_eval_workbench/logs/livelight-cuda0-debug-20261119-01/serve.sh；当前PID以/home/yankai/work/apps/visual-generated-eval-workbench/server.pid为准。
无需自动续跑；用户如仍无法访问，先确认客户端端口转发和刷新后的页面状态，再查看新作业记录。本轮没有后台agent值守。
