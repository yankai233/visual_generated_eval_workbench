> 最新修正：用户指出各图大小不一致，原因是先前按每行比例铺满宽度。现改为全局固定图框：默认4:5，768高/614宽，所有行与列使用相同尺寸；短行左对齐。可切换2:3、1:1、3:2，以及完整显示(contain)或铺满裁剪(cover)。预览同时显示整图和单图尺寸。原始图片始终等比，不拉伸；默认contain保留全部内容，cover明确裁边。静态canvas-board.js v6、export模块v2。
> 14项测试通过，新像素断言覆盖1:2/1:1/2:1不同源图在cover下严格填满相同410×512框，contain保留比例，SVG灯泡保留。实际IC-Light与LiveLight各导出完整/铺满两版，统一614×768单图框，数据未改变。证据logs/canvas-export-uniform-20261120-01/validation.json。文件output/tools/canvas-export/{iclight,livelight}-uniform{,-filled}.png。下文为先前导出方案历史记录。

# 画板文字清除与纯图导出

用户要求删除行说明、导出好看的紧凑画布，去掉编辑控件，尽量只有图像。

实现：canvas-board.js新增“清除说明”行按钮，清空label并走原自动保存和撤销流程。图片标题仍可直接选中删除。canvas-board-export.js独立负责原图拼接、PNG编码、预览与下载，不使用DOM截图。模板新增导出弹窗：图片高度512/768/1024/1536，图间距0/6/12/24，默认768与6px、仅图像。空格、纯文字行和说明默认忽略；可选保留行说明、图片标题与文字格子。图片完整保留比例，同样数量图片的整行宽度对齐，短行居中；灯泡SVG可以直接绘制且保留标记。PNG最大边16000、总像素6400万，超限等比缩小。

静态版本canvas-board.js v5，canvas-board.css v2，canvas-board-export.js v1，无后端改动或服务重启。画板数据本身不受导出影响，编辑后自动保存维持原实现。

验证：14项相关测试通过。新test_canvas_board_export_browser.py通过实际下载PNG与像素检查验证原图红/绿位置、6px缝隙、没有控件文字、SVG灯泡黄像素、无间距尺寸、行文字清除后自动保存及刷新。原自动保存/切换/冲突恢复/画板后端测试保持通过。

实际导出两个现有画板并逐个比较导出前后JSON完全一致，无浏览器错误：
output/tools/canvas-export/iclight-image-only.png，3121×3276
output/tools/canvas-export/livelight-image-only.png，3121×1712
已视觉检查两份导出，图片紧密排布，保留全部内容与灯泡，无标题/按钮/边框。浏览器弹窗截图与validation.json位于logs/canvas-export-20261120-01。

后续用户刷新页面→行上“清除说明”，或直接编辑清空标题；“导出画布”打开干净预览→“下载PNG”。无需训练、推理或GPU。原用户的行名与图片未擅自清空。
