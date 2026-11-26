"""IC-Light adapters using the existing isolated-process transport."""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Mapping

from PIL import Image

from src.pipelines.base import GenerationRequest, GenerationResult, PipelineControl, ProgressCallback
from src.pipelines.outpainting_adapter import ExternalOutpaintingPipeline


class ICLightPipeline(ExternalOutpaintingPipeline):
    pipeline_group = "Relighting"
    parameter_size = "SD 1.5 UNet + IC-Light offset"
    supported_devices = ("cuda",)
    supports_cpu_offload = False
    bridge_script = Path(__file__).with_name("ic_light_bridge.py")
    bridge_stderr = subprocess.DEVNULL
    required_files = ("checkpoint",)
    required_directories = ("repo_path", "base_model_path", "text_encoder_path", "rmbg_model_path")
    mode = "fc"

    @classmethod
    def inspect_config(cls, config: Mapping[str, Any]) -> dict[str, Any]:
        status = super().inspect_config(config)
        if config.get("cpu_offload", False):
            status["issues"].append("当前 IC-Light 适配器不支持 CPU Offload，请设置 cpu_offload: false")
        repo = Path(str(config.get("repo_path", "")))
        entry = "gradio_demo_bg.py" if cls.mode == "fbc" else "gradio_demo.py"
        if not (repo / entry).is_file():
            status["issues"].append(f"IC-Light 入口不存在: {repo / entry}")
        status["available"] = not status["issues"]
        return status

    def __call__(self, request: GenerationRequest, *,
                 progress_callback: ProgressCallback | None = None,
                 control: PipelineControl | None = None) -> GenerationResult:
        count = 2 if self.mode == "fbc" else 1
        if request.task_type not in self.supported_tasks or len(request.input_images) != count:
            raise ValueError(f"{self.display_name} 需要 {count} 张输入图；背景版顺序为前景、背景")
        if request.width % 64 or request.height % 64:
            raise ValueError("IC-Light 输出宽高必须为 64 的倍数")
        if control:
            control.checkpoint()
        temporary = Path(tempfile.mkdtemp(prefix="workbench-iclight-"))
        try:
            self._send({"type": "generate", "request": {
                "id": request.id, "task_type": request.task_type,
                "input_images": [str(p) for p in request.input_images],
                "prompt": request.prompt, "negative_prompt": request.negative_prompt,
                "seed": request.seed if request.seed is not None else 12345,
                "width": request.width, "height": request.height,
                "num_inference_steps": request.num_inference_steps,
                "extra": request.extra, "output": str(temporary / "generated.png"),
            }})
            message = self._receive("result", timeout=float(self.config.get("generation_timeout", 600)),
                                    control=control, progress_callback=progress_callback)
            with Image.open(message["output"]) as opened:
                result = opened.convert("RGB").copy()
            return GenerationResult(images=[result], metadata=message.get("metadata", {}))
        finally:
            shutil.rmtree(temporary, ignore_errors=True)
