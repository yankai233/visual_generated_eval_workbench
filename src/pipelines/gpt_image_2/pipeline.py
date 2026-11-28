"""Run the local image2 Azure client as a workbench pipeline."""
import importlib.util
import io
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageOps

from src.pipelines.base import BaseGenerationPipeline, GenerationResult


CLIENT_PATH = Path(os.environ.get(
    "AZURE_IMAGE2_CLIENT_PATH", Path.home() / ".local/share/visual_generated_eval_workbench/image2.py"
)).expanduser()
KEY_FILE = Path.home() / ".config/visual-generated-eval-workbench/azure-image2-api-key"
QUALITIES = ("low", "medium", "high", "auto")


def _api_key():
    key = os.environ.get("AZURE_IMAGE2_API_KEY", "").strip()
    if not key and KEY_FILE.is_file():
        key = KEY_FILE.read_text().strip()
    return key


class GPTImage2Pipeline(BaseGenerationPipeline):
    pipeline_name = "gpt_image_2"
    display_name = "GPT Image 2"
    pipeline_group = "Azure OpenAI"
    description = "通过 Azure OpenAI 生成或编辑图片，参考图按输入顺序发送至 Azure。"
    supported_devices = ("cpu",)
    supported_tasks = ("T2I", "TI2I", "MultiReference")
    max_reference_images = 16
    supports_cpu_offload = False
    default_num_inference_steps = 1

    @classmethod
    def inspect_config(cls, config):
        status = super().inspect_config(config)
        if config.get("quality", "medium") not in QUALITIES:
            status["issues"].append("quality 可选 low、medium、high 或 auto。")
        if not CLIENT_PATH.is_file():
            status["issues"].append(f"找不到 Azure 客户端 {CLIENT_PATH}")
        if not _api_key():
            status["issues"].append("请在服务端配置 Azure Image 2 API Key。")
        status["available"] = not status["issues"]
        return status

    @classmethod
    def from_pretrained(cls, config, device):
        status = cls.inspect_config(config)
        if not status["available"]:
            raise ValueError(" ".join(status["issues"]))
        spec = importlib.util.spec_from_file_location("azure_image2_client", CLIENT_PATH)
        client = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(client)
        return cls(client, config.get("quality", "medium"))

    def __init__(self, client, quality):
        self.client = client
        self.quality = quality

    def __call__(self, request, *, progress_callback=None, control=None):
        if control:
            control.checkpoint()
        if len(request.input_images) > self.max_reference_images:
            raise ValueError(f"最多支持 {self.max_reference_images} 张参考图。")
        client = self.client
        operation = "edits" if request.input_images else "generations"
        uri = (
            f"{client.DEFAULT_ENDPOINT}/openai/deployments/{client.DEFAULT_DEPLOYMENT}"
            f"/images/{operation}?api-version={client.DEFAULT_API_VERSION}"
        )
        job = {"prompt": request.prompt, "size": f"{request.width}x{request.height}"}
        with TemporaryDirectory(prefix="gpt-image-2-") as directory:
            folder = Path(directory)
            if request.input_images:
                job["images"] = []
                for index, source in enumerate(request.input_images, start=1):
                    target = folder / f"reference-{index}.png"
                    with Image.open(source) as image:
                        mode = "RGBA" if "A" in image.getbands() or "transparency" in image.info else "RGB"
                        ImageOps.exif_transpose(image).convert(mode).save(target)
                    job["images"].append(target.name)
            data = client.call_image_api(uri, {"api-key": _api_key()}, job, self.quality, folder)
        if control:
            control.checkpoint()
        with Image.open(io.BytesIO(data)) as image:
            result = image.copy()
        if progress_callback:
            progress_callback(1, 1)
        return GenerationResult(images=[result], metadata={
            "deployment": client.DEFAULT_DEPLOYMENT,
            "api_version": client.DEFAULT_API_VERSION,
            "operation": operation,
            "quality": self.quality,
        })
