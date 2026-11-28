"""Workbench adapter for official VeraRetouch Auto-Retouch."""

from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from src.pipelines.base import BaseGenerationPipeline, GenerationResult
from src.pipelines.outpainting_adapter import ExternalOutpaintingPipeline


class _VeraRetouchBridge(ExternalOutpaintingPipeline):
    method = pipeline_name = "veraretouch"
    display_name = "VeraRetouch"
    description = "官方 Auto-Retouch 权重。输入一张原图，输出修图结果和修图说明。"
    pipeline_group = "Relighting"
    supported_tasks = ("TI2I",)
    max_reference_images = 1
    reference_limit_note = "输入一张原图，采用模型内置 Auto-Retouch 指令。"
    requires_prompt = False
    default_num_inference_steps = 1
    required_directories = ("checkpoint",)
    bridge_script = Path(
        "/home/xianxiaole/Code/yankai/projects/pythonlearn/Image-Generate-Filed/relighting/src/VeraRetouch/scripts/workbench_worker.py"
    )
    bridge_stderr = None

    @classmethod
    def inspect_config(cls, config):
        status = super().inspect_config(config)
        checkpoint = Path(config["checkpoint"]).expanduser() if config.get("checkpoint") else None
        if checkpoint is not None and checkpoint.is_dir():
            for name in ("config.json", "tokenizer_config.json", "added_tokens.json",
                         "special_tokens_map.json", "merges.txt", "vocab.json", "model.safetensors"):
                path = checkpoint / name
                if not path.is_file():
                    status["issues"].append(f"缺少 VeraRetouch 模型文件: {path}")
                elif name == "model.safetensors" and path.stat().st_size != 2_286_211_972:
                    status["issues"].append(f"VeraRetouch 权重大小不匹配: {path}")
        if not cls.bridge_script.is_file():
            status["issues"].append(f"推理入口不存在: {cls.bridge_script}")
        status["available"] = not status["issues"]
        return status

    def __call__(self, request, *, progress_callback=None, control=None):
        if request.task_type not in self.supported_tasks or len(request.input_images) != 1:
            raise ValueError("VeraRetouch Auto-Retouch 需要一张原图。")
        if control:
            control.checkpoint()
        with TemporaryDirectory(prefix="workbench-veraretouch-") as directory:
            output = Path(directory) / "generated.png"
            self._send({"type": "generate", "request": {
                "input_image": str(request.input_images[0]),
                "seed": self.config["seed"] if request.seed is None else request.seed,
                "output": str(output),
            }})
            result = self._receive(
                "result", timeout=float(self.config["generation_timeout"]),
                control=control, progress_callback=progress_callback,
            )
            with Image.open(output) as image:
                return GenerationResult(images=[image.convert("RGB")], metadata=result["metadata"])


class VeraRetouch(BaseGenerationPipeline):
    pipeline_name = "veraretouch"
    display_name = _VeraRetouchBridge.display_name
    description = _VeraRetouchBridge.description
    pipeline_group = _VeraRetouchBridge.pipeline_group
    supported_tasks = _VeraRetouchBridge.supported_tasks
    max_reference_images = _VeraRetouchBridge.max_reference_images
    reference_limit_note = _VeraRetouchBridge.reference_limit_note
    requires_prompt = False
    default_num_inference_steps = 1
    supports_cpu_offload = False
    parameter_size = "0.63B"

    def __init__(self, bridge):
        self.bridge = bridge

    @classmethod
    def inspect_config(cls, config):
        return _VeraRetouchBridge.inspect_config(config)

    @classmethod
    def from_pretrained(cls, config, device):
        return cls(_VeraRetouchBridge.from_pretrained(config, device))

    def __call__(self, request, *, progress_callback=None, control=None):
        return self.bridge(request, progress_callback=progress_callback, control=control)
