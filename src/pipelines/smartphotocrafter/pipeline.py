"""Workbench adapter for the released SmartPhotoCrafter inference pipeline."""

from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from src.pipelines.base import GenerationResult
from src.pipelines.outpainting_adapter import ExternalOutpaintingPipeline


class SmartPhotoCrafter(ExternalOutpaintingPipeline):
    method = pipeline_name = "smartphotocrafter"
    display_name = "SmartPhotoCrafter"
    description = "官方权重。根据单张照片诊断并自动修复、修饰，无需用户提示词。"
    pipeline_group = "Relighting"
    supported_tasks = ("TI2I",)
    max_reference_images = 1
    reference_limit_note = "输入一张原图。使用模型自带诊断提示词。"
    requires_prompt = False
    default_num_inference_steps = 20
    required_files = ("vae_path",)
    required_directories = ("checkpoint",)
    bridge_script = Path(
        "/home/xianxiaole/Code/yankai/projects/pythonlearn/Image-Generate-Filed/relighting/src/SmartPhotoCrafter/scripts/workbench_worker.py"
    )
    bridge_stderr = None

    @classmethod
    def inspect_config(cls, config):
        status = super().inspect_config(config)
        checkpoint = Path(config["checkpoint"]) if config.get("checkpoint") else None
        if checkpoint is not None and checkpoint.is_dir():
            required = [
                "dit.safetensors", "vlm/model.safetensors.index.json",
                "dit_lora/adapter_config.json", "dit_lora/adapter_model.safetensors",
                "vlm_lora/adapter_config.json", "vlm_lora/adapter_model.safetensors",
            ]
            required.extend(f"vlm/model-{index:05d}-of-00004.safetensors"
                            for index in range(1, 5))
            status["issues"].extend(f"缺少权重: {checkpoint / name}"
                                    for name in required if not (checkpoint / name).is_file())
        if not cls.bridge_script.is_file():
            status["issues"].append(f"推理入口不存在: {cls.bridge_script}")
        status["available"] = not status["issues"]
        return status

    def __call__(self, request, *, progress_callback=None, control=None):
        if request.task_type not in self.supported_tasks or len(request.input_images) != 1:
            raise ValueError("SmartPhotoCrafter 需要一张输入图。")
        if control:
            control.checkpoint()
        with TemporaryDirectory(prefix="workbench-smartphotocrafter-") as directory:
            output = Path(directory) / "generated.png"
            self._send({"type": "generate", "request": {
                "input_image": str(request.input_images[0]),
                "seed": self.config.get("seed", 42) if request.seed is None else request.seed,
                "steps": request.num_inference_steps,
                "output": str(output),
            }})
            message = self._receive(
                "result", timeout=float(self.config["generation_timeout"]),
                control=control, progress_callback=progress_callback,
            )
            with Image.open(output) as generated:
                return GenerationResult(images=[generated.convert("RGB")], metadata=message["metadata"])
