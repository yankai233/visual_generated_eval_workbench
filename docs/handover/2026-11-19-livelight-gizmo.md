# LiveLight 灯泡与三轴拖动
用户要求参考截图实现灯泡以及可拖动XYZ轴，Z拖动时灯泡大小表达远近。使用现有光照编辑器，数值仍为u/v/z_rel，未改模型参数含义。

新增SVG灯泡和三轴手柄，X/Y按屏幕轴单独移动，Z沿显示箭头移远变小、反向移近变大。按下手柄不跳位置，指针捕获允许越过手柄拖动。边界轴朝图内转向，X/Y标记正负方向，Z沿显示箭头为移远。数值及滑条双向同步，取消/应用/会话持久化继续沿用现有实现。

代码：src/web/static/livelight-controls.js、css与三处缓存版本；测试tests/test_livelight_controls_browser.py。
浏览器回归已通过（2项覆盖：单轴隔离、Z大小/输入同步、自由拖动、应用/取消、配置默认值、会话迁移恢复、提交参数与可选prompt）；无GPU推理变化，无需重新生成。日志：/home/yankai/work/projects/visual_generated_eval_workbench/logs/livelight-gizmo-20261119-01。任务：/home/yankai/agent/run_task_manager/Complete/livelight-gizmo-20261119-01.md。当前服务静态资源热读取，未重启服务。
已完成实际页面截图检查：默认/近/远/600px窄屏；四个图片角落共12个轴手柄均通过命中检查，无JS错误。灯泡宽度近/远分别为 {'near': 63.45263671875, 'far': 30.70068359375}。截图见日志目录 gizmo.png、gizmo-near.png、gizmo-far.png、gizmo-mobile.png。
剩余：无。服务保持运行，刷新页面获取最新资源。并行IC-Light修改保留；无GPU资源占用，对话结束后无持续监控。
