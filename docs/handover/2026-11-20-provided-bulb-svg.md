# 用户指定SVG灯泡与可调颜色/大小

用户提供完整SVG，要求全部替换为该样式、可以改颜色且更大。原样保存6条path的d和原有白底/金色球体/珊瑚底座/蓝色触点/深色轮廓，资源在src/web/static/icons/relighting-bulb.svg。主色path添加data-bulb-color以便改变填色。

默认176×176统一图标（同一512×640展示坐标），参考形状与原始SVG一致。图标边界在画内，原光源锚点作为data-anchor-x/y记录。light_annotations.py使用同一SVG资源；replace_bulb_style.py已替换平台output下全部76份已有灯泡SVG。嵌入的原始PNG href逐个SHA256一致，没有模型推理、图像内容或画板布局变更。迁移日志保存旧灯泡节点，可恢复旧外观。

新canvas-board-bulbs.js为画板和PNG导出共用的展示转换；顶部灯泡颜色和大小统一作用当前画板所有灯泡。颜色只改主球体，保留用户图标的轮廓和底座配色；大小中128/大176/更大224。设置存于各格子provenance.bulb_color/bulb_size，不需后端schema变更或服务重启；沿现有自动保存/撤销/副本机制持久化。原始SVG不被单个画板的颜色设置改写，其他画板独立。新放图和全局设置使用同一默认样式。

静态版本canvas-board.js v8、export v4、bulbs v1，图片cache标记provided-svg-20261120-v1，防止旧标记缓存。15项相关测试通过，新test_canvas_board_bulbs_browser.py验证两格全局改色/放大、保存后刷新恢复、6条path不变、原始PNG不变和导出PNG中实际出现所选绿色像素；原布局/空位/导出/保存/冲突测试继续通过。

证据：/home/yankai/work/projects/relighting/logs/provided-bulb-svg-20261120-01/validation.json，76份迁移列表migration.json，两张实际画板与控件截图，provided-bulb-preview.png纯图导出。已人工查看默认大小，轮廓与细节在200px卡片中清晰可辨。

本次仅展示代码与矢量素材更新，未改用户画板数据、未重跑模型。刷新页面即可使用控件；之前已下载的PNG不自动改变，重新导出采用新样式及当前颜色/大小。
