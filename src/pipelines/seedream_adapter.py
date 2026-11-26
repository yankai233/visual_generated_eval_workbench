"""BytePlus ModelArk image generation for the Seedream workbench pipelines."""
import base64
import io
import os
from pathlib import Path

import httpx
from PIL import Image

from .base import BaseGenerationPipeline, GenerationResult


API_URL = "https://ark.ap-southeast.bytepluses.com/api/v3/images/generations"
KEY_FILE = Path.home() / ".config/visual-generated-eval-workbench/ark-api-key"


def _api_key():
    key = os.environ.get("ARK_API_KEY", "").strip()
    if not key and KEY_FILE.is_file():
        key = KEY_FILE.read_text().strip()
    return key


def _reference_image(path):
    with Image.open(path) as image:
        # Upload only decoded image content; preserve transparency in reference assets.
        image = image.convert("RGBA" if ("A" in image.getbands() or "transparency" in image.info) else "RGB")
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


class SeedreamPipeline(BaseGenerationPipeline):
    pipeline_group = "Seedream"
    supported_devices = ("cpu",)
    supported_tasks = ("T2I", "TI2I", "MultiReference")
    max_reference_images = 10
    supports_cpu_offload = False
    default_num_inference_steps = 1
    description = "通过 BytePlus API 生成或编辑图片，参考图会发送至 BytePlus。"

    @classmethod
    def inspect_config(cls, config):
        status = super().inspect_config(config)
        if not isinstance(config.get("model_id"), str) or not config["model_id"].strip():
            status["issues"].append("请填写 BytePlus model_id。")
        if not _api_key():
            status["issues"].append(f"请设置 ARK_API_KEY 或配置服务端文件 {KEY_FILE}。")
        status["available"] = not status["issues"]
        return status

    @classmethod
    def from_pretrained(cls, config, device):
        status = cls.inspect_config(config)
        if not status["available"]:
            raise ValueError(" ".join(status["issues"]))
        instance = cls()
        instance.model_id = config["model_id"].strip()
        return instance

    def __call__(self, request, *, progress_callback=None, control=None):
        if control:
            control.checkpoint()
        if len(request.input_images) > self.max_reference_images:
            raise ValueError(f"{self.display_name} 最多支持 {self.max_reference_images} 张参考图。")
        payload = {
            "model": self.model_id,
            "prompt": request.prompt,
            "size": f"{request.width}x{request.height}",
            "response_format": "b64_json",
            "watermark": False,
        }
        if request.input_images:
            images = [_reference_image(path) for path in request.input_images]
            payload["image"] = images[0] if len(images) == 1 else images
        response = httpx.post(API_URL, json=payload, timeout=240,
                              headers={"Authorization": f"Bearer {_api_key()}"})
        if not response.is_success:
            try:
                error = response.json().get("error", {})
                message = error.get("message") or error.get("code")
            except (ValueError, AttributeError):
                message = None
            raise RuntimeError(f"BytePlus HTTP {response.status_code}: {message or response.reason_phrase}")
        item = response.json()["data"][0]
        if not item.get("b64_json"):
            raise RuntimeError(f"BytePlus 未返回图像：{item.get('error', {}).get('message', '内容为空')}")
        with Image.open(io.BytesIO(base64.b64decode(item["b64_json"]))) as image:
            result = image.copy()
        if control:
            control.checkpoint()
        if progress_callback:
            progress_callback(1, 1)
        return GenerationResult(images=[result], metadata={"model_id": self.model_id})
