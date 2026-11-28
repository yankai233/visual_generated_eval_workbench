from src.pipelines.ic_light_adapter import ICLightPipeline


class ICLightBackgroundPipeline(ICLightPipeline):
    hidden_from_selector = True
    pipeline_name = "ic_light_fbc"
    method = "ic_light_fbc"
    mode = "fbc"
    display_name = "IC-Light · 背景条件重打光"
    description = "按顺序输入前景照片、目标背景；根据背景生成协调的光照与合成结果。"
    supported_tasks = ("BackgroundRelighting", "MultiReference")
    max_reference_images = 2
    reference_limit_note = "恰好 2 张图：第 1 张前景，第 2 张目标背景；输出不保证背景逐像素不变"
    default_num_inference_steps = 20
