from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator
from .canvas import CanvasInstruction


TaskType = Literal["T2I", "TI2I", "MultiReference", "Outpainting", "CanvasEdit", "Relighting", "LightGuidedRelighting", "LightGuidedVideoRelighting", "BackgroundRelighting"]


class SampleModel(BaseModel):
    id: str
    task_type: TaskType = "T2I"
    prompt: str = ""
    negative_prompt: str = ""
    input_images: list[str] = Field(default_factory=list)
    input_videos: list[str] = Field(default_factory=list)
    seed: int | None = None
    # IconArt's 1K protocol fixes the short edge; panoramic long edges reach 7561.
    width: int = Field(default=1024, ge=64, le=8192)
    height: int = Field(default=1024, ge=64, le=8192)
    num_inference_steps: int = Field(default=28, ge=1, le=1000)
    extra: dict[str, Any] = Field(default_factory=dict)
    comparison: dict[str, Any] = Field(default_factory=dict)
    benchmark_name: str | None = None

    @field_validator("id")
    @classmethod
    def validate_id(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("样本 id 不能为空")
        return value

    @model_validator(mode="after")
    def validate_task_images(self) -> "SampleModel":
        if self.task_type != "Outpainting" and max(self.width, self.height) > 4096:
            raise ValueError("非扩图样本的宽高不能超过 4096")
        image_count = len(self.input_images)
        if self.task_type == "LightGuidedVideoRelighting":
            if len(self.input_videos) != 1 or self.input_images:
                raise ValueError("视频重打光需要且只能提供一个视频")
            if max(self.width, self.height) > 640 or self.num_inference_steps != 4:
                raise ValueError("LiveLight 视频宽高不超过640，使用4步推理")
            fps = self.extra.get("video", {}).get("fps", 8)
            if isinstance(fps, bool) or fps not in (4, 8, 12):
                raise ValueError("视频输出帧率仅支持4、8、12 FPS")
        elif self.input_videos:
            raise ValueError("当前任务不接受视频")
        if self.task_type == "Relighting" and image_count != 1:
            raise ValueError("单图重打光需要且只能提供 1 张原图")
        if self.task_type == "LightGuidedRelighting" and image_count != 1:
            raise ValueError("光源引导的重打光需要且只能提供 1 张原图")
        if self.task_type == "BackgroundRelighting" and image_count != 2:
            raise ValueError("背景条件重打光需要 2 张图，顺序为前景图、目标背景图")
        if self.task_type in {"Relighting", "LightGuidedRelighting", "LightGuidedVideoRelighting", "BackgroundRelighting"} and (self.width % 64 or self.height % 64):
            raise ValueError("重打光宽高必须为 64 的倍数")
        if self.task_type == "TI2I" and image_count != 1:
            raise ValueError("TI2I 样本必须包含且只能包含一张输入图像")
        if self.task_type == "MultiReference" and image_count < 2:
            raise ValueError("MultiReference 样本必须包含至少两张参考图像")
        if self.task_type == "Outpainting" and image_count != 1:
            raise ValueError("Outpainting 样本必须包含且只能包含一张输入图像")
        if self.task_type == "CanvasEdit":
            if image_count != 2:
                raise ValueError("CanvasEdit 需要按顺序提供干净原图和画布标注图")
            canvas = CanvasInstruction.model_validate(self.extra.get("canvas", {}))
            self.extra["canvas"] = canvas.model_dump(mode="json")
        return self


class PipelineSelection(BaseModel):
    pipeline: str
    config_name: str
    config_yaml: str | None = Field(default=None, max_length=262144)
    gpu_ids: list[str] = Field(min_length=1)

    @field_validator("gpu_ids")
    @classmethod
    def unique_gpu_ids(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(value))


class BenchmarkSelection(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    language: Literal["zh", "en"] = "zh"
    # None selects all samples; an explicit empty list selects none.
    sample_ids: list[str] | None = Field(default=None, max_length=100_000)


class CreateJobRequest(BaseModel):
    input_mode: Literal["benchmark", "custom"]
    save_images: bool = True
    benchmarks: list[BenchmarkSelection] = Field(default_factory=list, max_length=100)
    benchmark_name: str | None = None
    benchmark_language: Literal["zh", "en"] = "zh"
    sample_ids: list[str] = Field(default_factory=list)
    custom_samples: list[SampleModel] = Field(default_factory=list)
    pipelines: list[PipelineSelection] = Field(min_length=1)
