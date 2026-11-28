"""LiveLight image adapter using the workbench's persistent subprocess bridge."""
from __future__ import annotations

import math
import shutil
import tempfile
from pathlib import Path
from typing import Any, Mapping

from PIL import Image

from src.pipelines.base import GenerationRequest, GenerationResult
from src.pipelines.outpainting_adapter import ExternalOutpaintingPipeline


DEFAULT_LIGHT = {"u": 0.2, "v": 0.35, "z_rel": 0.66,
                 "intensity": 1.0, "color": [1.0, 1.0, 1.0]}


def light_parameters(config: Mapping[str, Any], extra: Mapping[str, Any]) -> dict:
    light = {**DEFAULT_LIGHT, **config.get("light", {})}
    # Reuse the workbench's single-image relighting direction selector.
    direction = extra.get("ic_light", {}).get("light_source", "None")
    directions = {"Left Light": (0.2, 0.5), "Right Light": (0.8, 0.5),
                  "Top Light": (0.5, 0.2), "Bottom Light": (0.5, 0.8)}
    if direction in directions:
        light["u"], light["v"] = directions[direction]
    elif direction != "None":
        raise ValueError(f"不支持的光照方向: {direction}")
    light.update(extra.get("relighting", {}))
    if set(light) - set(DEFAULT_LIGHT):
        raise ValueError("relighting 仅接受 u/v/z_rel/intensity/color")
    for key in ("u", "v", "z_rel", "intensity"):
        light[key] = float(light[key])
        if not math.isfinite(light[key]):
            raise ValueError(f"光照参数 {key} 必须是有限值")
    if not 0 <= light["u"] <= 1 or not 0 <= light["v"] <= 1:
        raise ValueError("光源 u、v 必须在 [0, 1] 内")
    if light["z_rel"] <= 0 or light["intensity"] < 0:
        raise ValueError("z_rel 必须为正数，intensity 不能为负数")
    light["color"] = [float(c) for c in light["color"]]
    if len(light["color"]) != 3 or any(not math.isfinite(c) or not 0 <= c <= 1 for c in light["color"]):
        raise ValueError("color 必须是三个 [0, 1] 范围的 RGB 值")
    return light


class LiveLightPipeline(ExternalOutpaintingPipeline):
    pipeline_name = "livelight"
    display_name = "LiveLight"
    description = "光源引导的重打光：通过光源位置、深度、颜色和强度控制；文本仅作样例说明，不参与模型条件。"
    pipeline_group = "Relighting"
    supported_tasks = ("LightGuidedRelighting",)
    parameter_size = "SD Image Variations + ReferenceNet + LightGuider"
    max_reference_images = 1
    reference_limit_note = "1 张参考图；光照由配置 light 或样本 extra.relighting 指定"
    default_num_inference_steps = 4
    requires_prompt = False
    method = "livelight"
    bridge_script = Path(__file__).with_name("worker.py")
    # Keep stdout exclusively for one ready/result protocol message per request.
    bridge_stderr = None
    required_files = ("train_config", "ppd_checkpoint", "depth_encoder")
    required_directories = ("research_path", "checkpoint_dir", "ppd_root")

    @classmethod
    def inspect_config(cls, config: Mapping[str, Any]) -> dict[str, Any]:
        status = super().inspect_config(config)
        directory = Path(str(config.get("checkpoint_dir", "")))
        for name in ("reference_unet-110000.pth", "denoising_unet-110000.pth", "light_guider-110000.pth"):
            if not (directory / name).is_file():
                status["issues"].append(f"缺少官方权重 {directory / name}")
        try:
            status["lighting_defaults"] = light_parameters(config, {})
        except (ValueError, TypeError) as exc:
            status["issues"].append(str(exc))
        status.update(available=not status["issues"], configured_model_path=str(directory),
                      resolved_model_path=str(directory.resolve()))
        return status

    def __call__(self, request: GenerationRequest, *, progress_callback=None, control=None):
        if request.task_type not in self.supported_tasks or len(request.input_images) != 1:
            raise ValueError("LiveLight 需要单图重打光任务和一张输入图像")
        if min(request.width, request.height) < 64 or request.width % 64 or request.height % 64:
            raise ValueError("LiveLight 图像尺寸必须是 64 的倍数")
        timesteps = self.config.get("timesteps", [999, 666, 333, 0])
        if timesteps and len(timesteps) != request.num_inference_steps:
            raise ValueError("推理步数必须与配置 timesteps 长度一致；官方配置使用 4 步")
        light = light_parameters(self.config, request.extra)
        if control is not None:
            control.checkpoint()
        if progress_callback is not None:
            progress_callback(0, request.num_inference_steps)
        temporary = Path(tempfile.mkdtemp(prefix="workbench-livelight-"))
        try:
            self._send({"type": "generate", "request": {
                "id": request.id, "input_image": str(request.input_images[0]),
                "width": request.width, "height": request.height,
                "seed": request.seed if request.seed is not None else 42,
                "num_inference_steps": request.num_inference_steps,
                "light": light, "output": str(temporary / "generated.png"),
            }})
            message = self._receive("result", timeout=float(self.config.get("generation_timeout", 600)),
                                    control=control)
            with Image.open(message["output"]) as opened:
                image = opened.convert("RGB").copy()
            if progress_callback is not None:
                progress_callback(request.num_inference_steps, request.num_inference_steps)
            return GenerationResult(images=[image], metadata=message["metadata"])
        finally:
            shutil.rmtree(temporary, ignore_errors=True)
