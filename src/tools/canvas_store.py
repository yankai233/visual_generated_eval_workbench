"""Persistent free-layout boards, separate from image-instruction canvases."""
from __future__ import annotations

import fcntl
import json
import re
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import unquote, urlsplit
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator, model_validator

from src.data.sample_identity import atomic_json


def new_id() -> str:
    return uuid4().hex


class CanvasTextStyle(BaseModel):
    align: Literal["left", "center", "right"] = "left"
    font_size: int = Field(default=12, ge=8, le=72)
    font_family: Literal["sans", "serif", "handwriting", "mono"] = "sans"


class CanvasTextStyles(BaseModel):
    row_label: CanvasTextStyle = Field(default_factory=lambda: CanvasTextStyle(align="center"))
    column_label: CanvasTextStyle = Field(default_factory=lambda: CanvasTextStyle(align="center"))
    caption: CanvasTextStyle = Field(default_factory=lambda: CanvasTextStyle(align="center"))
    text: CanvasTextStyle = Field(default_factory=lambda: CanvasTextStyle(align="center", font_size=16))


class CanvasCell(BaseModel):
    id: str = Field(default_factory=new_id, pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    kind: Literal["empty", "image", "text"] = "empty"
    url: str = Field(default="", max_length=4096)
    caption: str = Field(default="", max_length=500)
    text: str = Field(default="", max_length=10000)
    caption_style: CanvasTextStyle | None = None
    text_style: CanvasTextStyle | None = None
    provenance: dict[str, str] = Field(default_factory=dict, max_length=20)

    @field_validator("url")
    @classmethod
    def local_image_url(cls, value: str) -> str:
        if not value:
            return value
        parsed = urlsplit(value)
        decoded = unquote(parsed.path)
        if (parsed.scheme or parsed.netloc or parsed.query or parsed.fragment
                or not decoded.startswith(("/files/output/", "/files/benchmarks/", "/files/outpainting-benchmark/"))
                or "\\" in decoded or any(part in {".", ".."} for part in decoded.split("/"))):
            raise ValueError("请选择平台图片，或上传本地图片")
        return value

    @model_validator(mode="after")
    def image_requires_url(self):
        if self.kind == "image" and not self.url:
            raise ValueError("图片格子缺少图片地址")
        return self


class CanvasLabelBox(BaseModel):
    column: int = Field(default=0, ge=0, le=39)
    columns: int = Field(default=1, ge=1, le=40)
    offset: int = Field(default=0, ge=0, le=20)
    lines: int = Field(default=1, ge=1, le=20)


class CanvasRow(BaseModel):
    id: str = Field(default_factory=new_id, pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    label: str = Field(default="", max_length=200)
    row_label_style: CanvasTextStyle | None = None
    label_box: CanvasLabelBox | None = None
    cells: list[CanvasCell] = Field(default_factory=list, max_length=40)


class CanvasLayout(BaseModel):
    title: str = Field(default="未命名 Canvas", min_length=1, max_length=120)
    cell_width: int = Field(default=240, ge=160, le=480)
    text_styles: CanvasTextStyles = Field(default_factory=CanvasTextStyles)
    column_labels: list[Annotated[str, Field(max_length=120)]] = Field(default_factory=list, max_length=40)
    rows: list[CanvasRow] = Field(default_factory=list, max_length=60)

    @model_validator(mode="after")
    def unique_ids(self):
        ids = [row.id for row in self.rows] + [cell.id for row in self.rows for cell in row.cells]
        if len(ids) != len(set(ids)):
            raise ValueError("行与格子的 ID 不能重复")
        if sum(len(row.cells) for row in self.rows) > 600:
            raise ValueError("一个 Canvas 最多容纳 600 个格子")
        return self


class CanvasConflict(ValueError):
    pass


class CanvasStore:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def _path(self, board_id: str) -> Path:
        if not re.fullmatch(r"[a-f0-9]{32}", board_id):
            raise ValueError("无效的 Canvas ID")
        path = self.root / f"{board_id}.json"
        if path.is_symlink():
            raise ValueError("无效的 Canvas 文件")
        return path

    @contextmanager
    def _locked(self):
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def read(self, board_id: str) -> dict:
        return json.loads(self._path(board_id).read_text(encoding="utf-8"))

    def list_boards(self) -> list[dict]:
        boards = []
        for path in self.root.glob("*.json"):
            if not re.fullmatch(r"[a-f0-9]{32}", path.stem) or path.is_symlink():
                continue
            try:
                board = self.read(path.stem)
            except FileNotFoundError:
                continue
            boards.append({key: board[key] for key in ("id", "title", "updated_at", "revision")})
        return sorted(boards, key=lambda board: board["updated_at"], reverse=True)

    def create(self, layout: CanvasLayout) -> dict:
        with self._locked():
            board = {**layout.model_dump(), "id": new_id(), "revision": 1,
                     "updated_at": datetime.now(timezone.utc).isoformat()}
            atomic_json(self._path(board["id"]), board)
            return board

    def save(self, board_id: str, layout: CanvasLayout, revision: int) -> dict:
        with self._locked():
            current = self.read(board_id)
            if revision != current["revision"]:
                raise CanvasConflict("该 Canvas 已在其他页面修改。本页内容已保留，可点击“另存为副本”。")
            board = {**layout.model_dump(), "id": board_id, "revision": revision + 1,
                     "updated_at": datetime.now(timezone.utc).isoformat()}
            atomic_json(self._path(board_id), board)
            return board

    def delete(self, board_id: str, revision: int) -> dict:
        with self._locked():
            if self.read(board_id)["revision"] != revision:
                raise CanvasConflict("该 Canvas 已更新，请重新打开后再删除")
            self._path(board_id).unlink()
            boards = self.list_boards()
            next_board = self.read(boards[0]["id"]) if boards else None
            return {"ok": True, "boards": boards, "next_board": next_board}
