"""One IC-Light entry; select fc/fbc from the ordered input images."""
from pathlib import Path

from src.pipelines.base import BaseGenerationPipeline
from src.pipelines.ic_light_fc.pipeline import ICLightForegroundPipeline
from src.pipelines.ic_light_fbc.pipeline import ICLightBackgroundPipeline


class ICLightAutoPipeline(BaseGenerationPipeline):
    pipeline_name = "ic_light"
    display_name = "IC-Light"
    description = "一张原图自动使用 fc；原图＋背景自动使用 fbc。两种输入保留独立任务。"
    pipeline_group = "Relighting"
    parameter_size = "SD 1.5 + IC-Light fc / fbc"
    supported_tasks = ("Relighting", "BackgroundRelighting")
    supported_devices = ("cuda",)
    supports_cpu_offload = False
    max_reference_images = 2
    reference_limit_note = "单图任务：1 张原图；背景任务：原图、背景，共 2 张"
    default_num_inference_steps = 25

    @classmethod
    def inspect_config(cls, config):
        issues = []
        for mode, backend in (("fc", ICLightForegroundPipeline), ("fbc", ICLightBackgroundPipeline)):
            child = {**config, "checkpoint": config.get(f"checkpoint_{mode}")}
            issues.extend(f"{mode}: {issue}" for issue in backend.inspect_config(child)["issues"])
        return {"available": not issues, "issues": issues,
                "configured_model_path": config.get("checkpoint_fc"),
                "resolved_model_path": str(Path(config.get("checkpoint_fc") or ".").resolve())}

    @classmethod
    def from_pretrained(cls, config, device):
        status = cls.inspect_config(config)
        if status["issues"]:
            raise ValueError("；".join(status["issues"]))
        return cls(config, device)

    def __init__(self, config, device):
        self.config, self.device = dict(config), device
        self.backend, self.mode = None, None

    def __call__(self, request, *, progress_callback=None, control=None):
        expected = {"Relighting": 1, "BackgroundRelighting": 2}.get(request.task_type)
        if expected is None or len(request.input_images) != expected:
            raise ValueError("IC-Light 单图任务需要1张原图；背景任务需要原图和背景2张图")
        mode = "fbc" if len(request.input_images) == 2 else "fc"
        if control:
            control.checkpoint()
        if self.mode != mode:
            self.close()
            config = {**self.config, "checkpoint": self.config[f"checkpoint_{mode}"]}
            # Mode defaults must not leak from fc into background conditioning.
            config["inference"] = {**self.config.get("inference", {}),
                                   **self.config.get(f"inference_{mode}", {})}
            config["inference"].setdefault("light_source", "Use Background Image" if mode == "fbc" else "None")
            config["inference"].setdefault("guidance_scale", 7.0 if mode == "fbc" else 2.0)
            cls = ICLightBackgroundPipeline if mode == "fbc" else ICLightForegroundPipeline
            self.backend = cls.from_pretrained(config, self.device)
            self.mode = mode
        if mode == "fbc":
            from dataclasses import replace
            extra = {**request.extra, "ic_light": {**request.extra.get("ic_light", {}),
                                                  "light_source": "Use Background Image"}}
            request = replace(request, extra=extra)
        result = self.backend(request, progress_callback=progress_callback, control=control)
        result.metadata["auto_selected_model"] = mode
        return result

    def close(self):
        if self.backend is not None:
            self.backend.close()
        self.backend, self.mode = None, None
