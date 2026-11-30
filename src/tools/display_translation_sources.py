"""Read display text from the workbench catalog without editing its sources."""
from pathlib import Path

from src.data.benchmark_loader import list_benchmarks, load_benchmark
from src.data.result_catalog import ResultCatalog
from src.tools.canvas_store import CanvasStore
from src.tools.display_translation import benchmark_prompt_text, needs_translation


def display_texts(benchmark_root: Path, result_root: Path, canvas_root: Path):
    for entry in list_benchmarks(benchmark_root):
        if entry.get("error"):
            continue
        for sample in load_benchmark(benchmark_root, entry["name"]):
            prompt = benchmark_prompt_text(sample)
            if not prompt["prompt_zh"]:
                yield prompt["prompt_original"]
            yield from (sample.extra.get(key) for key in ("title", "display_note", "evaluation_focus", "difficulty"))
            yield sample.negative_prompt
    for record in ResultCatalog(result_root, benchmark_root).records(derive_benchmark_identity=False):
        yield from (record.get(key) for key in ("prompt", "generation_prompt", "negative_prompt"))
        review = record.get("agent_review") or {}
        yield from (review.get(key) for key in ("diagnosis", "observation", "reason"))
        if isinstance(review.get("checks"), list):
            yield from review["checks"]
    store = CanvasStore(canvas_root)
    for entry in store.list_boards():
        try:
            board = store.read(entry["id"])
        except FileNotFoundError:
            continue
        for row in board.get("rows", []):
            for cell in row["cells"]:
                provenance = cell.get("provenance") or {}
                yield from (provenance.get(key) for key in ("prompt", "generation_prompt", "negative_prompt"))
                if not provenance.get("prompt_zh"):
                    yield provenance.get("prompt_original") or cell.get("text")


def collect_display_texts(benchmark_root: Path, result_root: Path, canvas_root: Path) -> list[str]:
    return list(dict.fromkeys(
        text for text in display_texts(benchmark_root, result_root, canvas_root)
        if isinstance(text, str) and needs_translation(text)
    ))
