"""Portable canvas instructions. Coordinates and widths are normalized to the image."""
from __future__ import annotations

import math
import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

from PIL import Image, ImageDraw, ImageFont, ImageOps
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

FONT_ROOT = Path(__file__).resolve().parents[1] / "web/static/fonts"
FONT_FILES = {"sans": "noto-sans-sc.ttf", "serif": "noto-serif-sc.ttf",
              "handwriting": "ma-shan-zheng.ttf", "mono": "dejavu-mono.ttf"}


@lru_cache(maxsize=1)
def font_coverage() -> dict[str, set[int]]:
    return {name: set(codes) for name, codes in json.loads((FONT_ROOT / "coverage.json").read_text()).items()}


class CanvasAnnotation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["ellipse", "rect", "arrow", "pen", "polygon", "text"]
    points: list[tuple[float, float]] = Field(min_length=1, max_length=2000)
    color: str = Field(default="#ef4444", pattern=r"^#[0-9a-fA-F]{6}$")
    width: float = Field(default=0.004, ge=0.001, le=0.03, allow_inf_nan=False)
    text: str = Field(default="", max_length=500)
    font_size: float = Field(default=0.026, ge=0.01, le=0.1, allow_inf_nan=False)
    font_family: Literal["default", "sans", "serif", "handwriting", "mono"] = "default"

    @field_validator("points")
    @classmethod
    def normalized_points(cls, points):
        if any(not math.isfinite(v) or not 0 <= v <= 1 for point in points for v in point):
            raise ValueError("画布坐标必须是 0 到 1 之间的有限数值")
        return points

    @model_validator(mode="after")
    def valid_shape(self):
        n = len(self.points)
        if self.type in {"ellipse", "rect", "arrow"}:
            if n != 2 or math.dist(*self.points) < 0.002:
                raise ValueError("圈选、矩形和箭头需要两个不同的端点")
            if self.type != "arrow" and any(abs(a - b) < 0.002 for a, b in zip(*self.points)):
                raise ValueError("圈选区域的宽高不能为零")
        if self.type in {"pen", "polygon"} and n < (3 if self.type == "polygon" else 2):
            raise ValueError("自由绘制或圈选的点数不足")
        if self.type == "text" and (n != 1 or not self.text.strip()):
            raise ValueError("文字标注需要一个位置和非空文字")
        return self


class CanvasInstruction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1] = 1
    width: int = Field(ge=64, le=4096)
    height: int = Field(ge=64, le=4096)
    annotations: list[CanvasAnnotation] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def spatial_instruction(self):
        if not any(a.type != "text" for a in self.annotations):
            raise ValueError("请至少圈选一个区域或绘制一条箭头")
        return self


@lru_cache(maxsize=128)
def canvas_font(size: int, cjk: bool = False, family: str = "default") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    if family != "default":
        filename = FONT_FILES["sans" if family == "mono" and cjk else family]
        path = FONT_ROOT / filename
        if path.is_file():
            return ImageFont.truetype(str(path), size)
        fallback = {
            "sans": (
                "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf" if cjk
                else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
            ),
            "serif": "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
            "handwriting": (
                "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf" if cjk
                else "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf"
            ),
        }.get(family)
        if fallback and Path(fallback).is_file():
            return ImageFont.truetype(fallback, size, index=2 if fallback.endswith(".ttc") else 0)
    paths = [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    if cjk:
        paths.insert(2, "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf")
    for path in paths:
        if Path(path).is_file():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size=size)


def render_canvas(source_path: Path, instruction: CanvasInstruction) -> tuple[Image.Image, Image.Image]:
    with Image.open(source_path) as opened:
        source = ImageOps.exif_transpose(opened).convert("RGB")
    if source.size != (instruction.width, instruction.height):
        raise ValueError("画布尺寸与原图不一致，请重新载入原图")
    w, h = source.size
    unit = min(w, h)
    layer = Image.new("RGBA", source.size)
    draw = ImageDraw.Draw(layer)
    for annotation in instruction.annotations:
        points = [(x * (w - 1), y * (h - 1)) for x, y in annotation.points]
        color = annotation.color
        stroke = max(1, round(annotation.width * unit))
        kind = annotation.type
        if kind in {"ellipse", "rect"}:
            (x1, y1), (x2, y2) = points
            box = [min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)]
            method = draw.ellipse if kind == "ellipse" else draw.rectangle
            method(box, outline=color, width=stroke)
        elif kind in {"pen", "polygon", "arrow"}:
            line = points + [points[0]] if kind == "polygon" else points
            draw.line(line, fill=color, width=stroke, joint="curve")
            if kind == "arrow":
                (x1, y1), (x2, y2) = points
                angle = math.atan2(y2 - y1, x2 - x1)
                length = min(math.dist(*points) * 0.3, max(stroke * 4, unit * 0.018))
                wings = [(x2 - length * math.cos(angle + delta), y2 - length * math.sin(angle + delta)) for delta in (-0.48, 0.48)]
                draw.line([wings[0], (x2, y2), wings[1]], fill=color, width=stroke, joint="curve")
        else:
            size = max(10, round(annotation.font_size * unit))
            # DroidSansFallback supplies CJK glyphs but has no Latin glyphs.
            # Select per character so mixed Chinese/English notes remain legible.
            for row, text in enumerate(annotation.text.splitlines()):
                x, y = points[0][0], points[0][1] + row * size * 1.2
                for char in text:
                    family = annotation.font_family
                    if family != "default" and ord(char) not in font_coverage()[FONT_FILES[family]]:
                        family = "sans" if ord(char) in font_coverage()[FONT_FILES["sans"]] else "default"
                    font = canvas_font(size, 0x2E80 <= ord(char) <= 0xFFFF, family)
                    draw.text((x, y), char, font=font, anchor="lt", fill=color,
                              stroke_width=max(1, size // 18), stroke_fill="#ffffff")
                    x += font.getlength(char)
    return Image.alpha_composite(source.convert("RGBA"), layer).convert("RGB"), layer


def canvas_baseline_prompt(user_text: str) -> str:
    return user_text.strip()
