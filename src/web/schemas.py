from pydantic import BaseModel
from src.data.canvas import CanvasInstruction


class SaveConfigRequest(BaseModel):
    content: str


class RenderCanvasRequest(BaseModel):
    source_path: str
    canvas: CanvasInstruction
