# LiveLight 交互光照控制交接

更新时间：2026-11-19T21:38:25+08:00

## 用户目标与边界
用户要求评测台支持LiveLight的光源位置(x,y,z)移动、颜色、亮度。目标平台是7861的图像生成工作台。本实现采用原图上拖动X/Y和Z深度滑条/数值输入；X/Y为图内归一化坐标，Z为主体参考深度倍数，与LiveLight原有u/v/z_rel一致，不冒充米制世界坐标。编辑器是参数位置示意；用户应用后点击生成才进行模型推理，不提供假装实时重光照的滤镜预览。

## 文件规划与实现
- src/web/static/livelight-controls.js/css：独立原图光源编辑器，拖动、键盘微调、XYZ滑条/输入、颜色/HEX、亮度、方向/颜色预设、恢复配置、应用/取消。
- workspace.js：仅在LiveLight单图任务显示，读取配置默认值，传extra.relighting，保存/恢复参数及已上传参考图。Benchmark继续使用自己的光照参数。
- src/pipelines/livelight/pipeline.py：inspect_config公开有效lighting_defaults，复用现有参数验证与真实模型输入。
- app.js/index.html：缓存版本更新。
- tests/test_livelight_controls_browser.py：拖动/坐标映射、Z与亮度、颜色、取消、配置切换、刷新、Benchmark隔离及IC-Light控件不变。

## 当前状态
代码、15项相关回归测试、浏览器视觉检查和真实GPU0生成均已完成。平台其他代码与未提交改动保留，尤其IC-Light的数据分组改动。本次没有改动模型权重或推理数学。

## 定位与后续
记录：/home/yankai/agent/run_task_manager/Complete/livelight-controls-20261119-01.md
日志：/home/yankai/work/projects/relighting/logs/livelight-controls-20261119-01
验证用GPU0，CPU offload；工作台服务变更前先确认没有活跃作业。启动新的验证脚本到tmux，记录真实请求和输出metadata，确认xyz/color/intensity实际进入模型。浏览器环境需LD_LIBRARY_PATH=/tmp/chrome-libs/usr/lib/x86_64-linux-gnu。

## 最终实现与验证
完成时间：2026-11-19T21:48:21+08:00。测试和验证控制器已退出，无本任务GPU显存预留；7861共享工作台继续运行。
编辑入口在原图上方。图片按比例展示，指针坐标相对图像区域归一化，拖动标记不修改源图。Z为相对深度，颜色支持HEX与预设，亮度支持滑条与输入。支持键盘、取消/应用、恢复配置、配置切换、页面刷新和工作区克隆。未应用的草稿不会提交。
inspect_config返回lighting_defaults。页面用当前配置初始化，控件写入extra.relighting；Benchmark模式继续用固定样例条件，IC-Light的方向控件不变。
通过15项测试：新编辑器全流程、空Prompt、持久桥接/参数校验、IC-Light回归及已有工作区交互。浏览器视觉检查发现按钮易被固定高度区域遮住，已前移并增加视口内可见性断言。
真实作业：ff6aca492416，GPU0，空Prompt，512×512，4步。实际拖动到X0.78/Y0.28，Z0.85，#66AAFF，亮度1.25；请求与模型metadata完全一致，并核验light_camera深度/anchor=0.85。生成成功、图像HTTP200、无JS错误。
结果：/home/yankai/work/projects/visual_generated_eval_workbench/output/gen/livelight/users/u-2ca580dfe9b7b2056a5dc68ce4fceb634b0042b669af4c0ee4ce7d1ef0926d85-8b5f2503d0b78917-20261119T214416_218475+0800/generated.png
界面预览：/home/yankai/work/projects/relighting/logs/livelight-controls-20261119-01/editor-final.png
复现清单：/home/yankai/work/projects/relighting/logs/livelight-controls-20261119-01/manifest.json
服务已经具备新lighting_defaults元数据，因此复用现有平台，没有为本次验证再次重启；当前服务PID以/home/yankai/work/apps/visual-generated-eval-workbench/server.pid为准。JS/CSS版本已更新到controls-2，用户需刷新页面。
后续使用：LiveLight/default → 自定义 → Relighting单图重打光 → 上传图像 → 编辑光照 → 应用光照 → 开始生成。不提供实时模型渲染；窗口只显示光源位置，实际图像在生成完成后显示。
本任务已完成，不存在后台agent值守或待继续的验证。
