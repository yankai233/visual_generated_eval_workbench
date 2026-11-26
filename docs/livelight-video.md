# LiveLight 光源引导的视频重打光

在任务下拉框选择“光源引导的视频重打光（上传 / 摄像头）”，会自动切换到 LiveLight 视频 / default。图像任务继续使用原 LiveLight Pipeline。

1. 上传 MP4/WebM/MOV/MKV，或点击“打开摄像头”，在浏览器允许访问后开始录制，再点击“停止录制”。
2. 视频处理完成后可播放原视频；“编辑光照”使用视频首帧定位光源，设置XYZ、颜色和亮度。
3. 选择4、8、12 FPS，点击开始生成。视频在结果区播放并可下载，在结果对比中选择“LiveLight 视频”可查看历史结果。

摄像头通过用户浏览器访问，需HTTPS或localhost；音频不采集。录制停止、关闭摄像头、切换任务/Benchmark、移除工作区、页面退出时释放摄像头。授权取消后迟到的MediaStream也会立即关闭。当前是录制后生成，不是实时摄像头重打光。

输入最大200MB、最长30秒。浏览器录制到30秒自动停止；超过时长的上传会被拒绝，不会静默截取。上传规范化为MP4，保留文件内可解码的音轨；输出原音轨在存在时重编码为AAC。默认输出长边512，尺寸按64倍数对齐，最大640，固定4步推理。输出帧率改变帧采样密度，保持视频时长；每个视频使用一组固定的光源参数，各帧按对应深度重新计算MPLI。

独立接口input_videos、LightGuidedVideoRelighting，不把视频路径作为图片传入。原视频按内容指纹归档到output/gen/.cases；MP4与首帧PNG、request/config/result一起保存。视频任务强制保存，当前不提供临时内存视频模式。

模型复用官方Stage-3 per-frame-reference wrapper：configs/local/video.yaml、temporal_module-20000.pth。16帧历史/4帧滑动窗口，PPD逐帧深度缓存。输入分辨率改变时重新加载Stage-3模型；首个请求的计时包含这次延迟加载，metadata单列stage3_model_load_seconds。模型worker独立使用relight环境；工作台使用diffusers环境。CPU Offload配置不适用于当前视频worker，GPU内存不足会报告错误，不自动换卡。

## 验证

35项后端检查、5项浏览器检查通过，涵盖上传规范化、非法文件/限额、视频指纹归档、结果保存/对比、同一管道读操作中多条progress与result消息、图像旧功能回归。浏览器使用模拟摄像头和真实getUserMedia/MediaRecorder执行录制上传，验证权限拒绝/取消、任务切换释放、参数与会话恢复。没有访问用户物理摄像头。

实际GPU0作业227624cb700e完成512×512、2秒、8帧、4FPS，确认temporal checkpoint实际加载、未恢复模型参数为空。浏览器结果播放、字节一致下载、结果对比播放、移除工作区停止播放均通过。模型执行约49.7秒，其中Stage-3加载约27.5秒；不据此声称实时速度或30秒长片质量已验证。

输出：/home/yankai/work/projects/visual_generated_eval_workbench/output/gen/livelight_video/users/u-4f26ba680e545831c9add610616357cd80fd50f0df1db06a609bbfda40a361e9-8b5f2503d0b78917-20261120T114812_565232+0800/generated.mp4
日志、请求、截图、模型metadata和代码指纹：/home/yankai/work/projects/visual_generated_eval_workbench/logs/livelight-video-20261120-01
