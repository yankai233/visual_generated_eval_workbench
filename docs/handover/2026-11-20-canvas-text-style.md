# Canvas 行标题与图片说明文字样式

用户截图要求行标题、图片说明居中，并调整字体大小与字体。新增文字样式栏，可选择全部图片说明、全部行标题、全部文字格子，点击实际文字会切换到当前文字。支持左/中/右对齐、8–72px字号，以及本地已有思源黑体/宋体/手写/等宽字体。

CanvasLayout.text_styles存全局默认样式，CanvasRow.row_label_style与CanvasCell.caption_style/text_style存可选覆盖，Pydantic枚举和数值范围校验。旧画布缺字段时按原先左对齐与12/16px回退。批量修改只更新指定属性，不擦除其他单独样式。样式纳入layout/自动保存/草稿/副本/撤销；行标题输入跨度为本行图片总宽度，动作按钮独立一行，居中对齐本行图片。

导出composeBoardImage复用同一字体映射与样式解析，等待本地字体加载，按输出图尺寸缩放字号，行标题与图片说明支持换行与动态文字区域高度。保留原有纯图片导出模式，导出文字需勾选“保留说明文字”。

验证：15项相关测试全部通过（持久化/非法样式、自动保存、切换、撤销、字体/字号/对齐、真实PNG像素位置与大小、既有纯图导出）。线上API创建临时样式测试画布，读回确认后删除该测试画布；未更改用户原画布。示例截图与导出使用独立测试存储，供视觉验收。

代码：src/tools/canvas_store.py；src/web/static/canvas-board-typography.js、canvas-board.js、canvas-board-export.js、canvas-board.css；src/web/templates/canvas-board.html。
日志：/home/yankai/work/projects/visual_generated_eval_workbench/logs/canvas-text-style-20261120；截图editor.png，实际导出formatted-export.png，live-api.json。
服务已在无生成任务时重启，tmux=canvas-text-style-server-20261120，PID=3353454，启动脚本/home/yankai/work/projects/visual_generated_eval_workbench/logs/canvas-text-style-20261120/serve.sh。刷新Canvas页面使用。剩余事项无；对话结束后无持续监控。
