# 人物重光照三模型对比

[总画板](http://127.0.0.1:7861/canvas#35bb1b89794d4709993171b7595880f1) · [指定i3人物四背景](http://127.0.0.1:7861/canvas#8b2ea45c5a0e40e5980fd34635995d56)

20个共同条件，IC-Light / LiveLight / Qwen-Image-2.1共60个结果。5个人物组各4条件；新增指定imgs/i3.png与晴天沙滩、3.webp、4.webp、15.png四背景。人物方向原图一致；背景比较中LiveLight使用明确展示的抠图合成输入与手工数值灯光，IC-Light/Qwen使用原人物和参考背景。LiveLight不具备原生背景条件接口。

三个Benchmark的case_id完全相同，各20例：relight_people_ic_light_v1、relight_people_livelight_v1、relight_people_qwen_image_2_1_v1，分别配对应模型运行。Qwen使用本地Qwen-Image-2.1模型，40步。此次新增44图使用GPU2/3；其余16图复用已有真实记录。原始PNG、实际请求和耗时均可在生成记录中追踪。

部分LiveLight背景结果有明显脸部失真，已确认输入脸部完整并原样保留；这里是定性对比，不是质量通过声明或论文指标。

画板支持删除内容保留空位及原位导出白块、行间插行、自动保存。灯泡全部统一放大，旧文字条与箭头已清理；导出文字随图片高度缩放，可调整大小。

证据：/home/yankai/work/projects/relighting/logs/relight-comparison-20261120-01/audit.json与browser-validation.json。完整交接见relighting/src/IC-Light/docs/handover/2026-11-20-three-model-comparison.md。
