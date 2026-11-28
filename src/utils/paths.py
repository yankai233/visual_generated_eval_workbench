import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = PROJECT_ROOT / "src"
ASSETS_ROOT = PROJECT_ROOT / "assets"
BENCHMARK_ROOT = ASSETS_ROOT / "GenBench"
CONFIG_ROOT = PROJECT_ROOT / "configs"
OUTPUT_ROOT = PROJECT_ROOT / "output"
GEN_OUTPUT_ROOT = OUTPUT_ROOT / "gen"
MATRIX_OUTPUT_ROOT = OUTPUT_ROOT / "matrix"
UPLOAD_ROOT = OUTPUT_ROOT / ".uploads"
MARKDOWN_ROOT = OUTPUT_ROOT / "tools" / "markdown"
WEB_ROOT = SRC_ROOT / "web"
TEMPLATE_ROOT = WEB_ROOT / "templates"
STATIC_ROOT = WEB_ROOT / "static"
OUTPAINTING_ROOT = Path(os.environ.get(
    "OUTPAINTING_ROOT", Path.home() / "Code/yankai/projects/pythonlearn/Image-Generate-Filed/Outpainting"
)).expanduser().resolve()
OUTPAINTING_MODEL_ROOT = Path(os.environ.get(
    "OUTPAINTING_MODEL_ROOT", Path.home() / "Code/yankai/projects/Data/Model/Outpainting"
)).expanduser().resolve()
OUTPAINTING_PYTHON = Path(os.environ.get(
    "OUTPAINTING_PYTHON", Path.home() / "miniconda3/envs/yankai_outpainting/bin/python"
)).expanduser()
OUTPAINTING_BENCHMARK_ROOT = OUTPAINTING_ROOT / "benchmark"
OUTPAINTING_EVAL_ROOT = OUTPAINTING_ROOT / "output" / "eval"
OUTPAINTING_RESEARCH_ROOT = OUTPAINTING_ROOT / "research"


def expand_outpainting_paths(value):
    """Expand explicit root tokens in Outpainting descriptors and YAML configs."""
    if isinstance(value, dict):
        return {key: expand_outpainting_paths(item) for key, item in value.items()}
    if isinstance(value, list):
        return [expand_outpainting_paths(item) for item in value]
    if isinstance(value, str):
        for name, root in {
            "OUTPAINTING_ROOT": OUTPAINTING_ROOT,
            "OUTPAINTING_MODEL_ROOT": OUTPAINTING_MODEL_ROOT,
            "OUTPAINTING_PYTHON": OUTPAINTING_PYTHON,
        }.items():
            token = "${" + name + "}"
            if value == token or value.startswith(token + "/"):
                return str(root) + value[len(token):]
    return value


def ensure_project_dirs() -> None:
    for path in (
        BENCHMARK_ROOT,
        CONFIG_ROOT,
        GEN_OUTPUT_ROOT,
        MATRIX_OUTPUT_ROOT,
        UPLOAD_ROOT,
    ):
        path.mkdir(parents=True, exist_ok=True)
