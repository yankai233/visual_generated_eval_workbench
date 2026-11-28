# LiveLight 视频与摄像头接入
用户要求在评测台新增支持视频、摄像头的LiveLight任务。实现独立LightGuidedVideoRelighting和livelight_video pipeline，使用现有Stage-3时序权重，不以逐帧图像模型替代。沿用图像任务光源编辑器。

当前新增视频上传规范化（MP4/WebM/MOV/MKV，200MB/30秒上限），浏览器getUserMedia+MediaRecorder录制与关闭清理、源视频播放/首帧用于光源编辑，输出4/8/12FPS。视频输入独立input_videos，指纹归档包含视频内容；输出MP4+poster、结果页播放下载、结果对比中播放。视频结果要求保存。

模型路径沿用集中目录。Stage-3video_config=/home/yankai/work/projects/relighting/src/LiveLight/configs/local/video.yaml，checkpoint temporal_module-20000.pth。深度逐帧PPD，视频worker独立relight环境，Stage-3模型按请求尺寸延迟加载，耗时记录含首次尺寸加载；GPU固定物理0，不抢其他任务。输出长边默认512，最大640。

当前代码已实现，尚未测试/部署，可能有接口错误。下一步先CPU路由/协议测试、浏览器上传和摄像头（模拟设备权限与真实MediaRecorder），再空闲时重启7861、GPU0实际生成短视频。所有检查成功才完成。
日志：/home/yankai/work/projects/visual_generated_eval_workbench/logs/livelight-video-20261120-01；任务：/home/yankai/agent/run_task_manager/Complete/livelight-video-20261120-01.md。并行IC-Light和其他未提交代码必须保留。旧服务只加载旧Python，但静态文件热读取，未重启前新视频接口不可用。

## 已完成
实现、部署和验证全部完成。35项后端检查通过。浏览器首轮4通过1失败是测试注入返回函数被Playwright执行，修正测试表达式后剩余1项通过；共5个逻辑检查成功。GPU脚本首轮误操作视频模式隐藏的图片比例开关，未提交任务；第二轮实际通过GPU0作业227624cb700e。
GPU0完成512×512 8帧2秒MP4，temporal_module_used=true且denoising_unrestored_parameters为空。下载SHA256和原文件一致，结果对比中视频可播放。结果播放在移除工作区时停止。摄像头只以浏览器模拟设备验证，不声称访问用户设备。
GPU模型子进程已退出。服务继续在livelight-video-server-20261120-01 tmux运行，serve.sh位于日志目录。后端任务均完成；后续若服务停止，在确认7861空闲后运行该脚本。用户刷新页面即可使用。
使用说明docs/livelight-video.md，复现记录manifest.json，输出路径与参数见gpu-verification.json。剩余事项：无；未测试30秒长片质量，不声称实时推理。对话结束后无持续监控。
