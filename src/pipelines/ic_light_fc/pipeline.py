from src.pipelines.ic_light_adapter import ICLightPipeline


class ICLightForegroundPipeline(ICLightPipeline):
    hidden_from_selector = True
    pipeline_name = "ic_light_fc"
    method = "ic_light_fc"
    mode = "fc"
    display_name = "IC-Light · 单图重打光"
    description = "输入照片与光照文字；可选渐变初始化。支持原版前景提取和保留整图的场景测试。"
    supported_tasks = ("Relighting", "TI2I")
    max_reference_images = 1
    reference_limit_note = "1 张原始照片；光照方向可在任务选项或 YAML 中设置"
    default_num_inference_steps = 25
