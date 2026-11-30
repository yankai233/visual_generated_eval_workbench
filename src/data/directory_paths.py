"""Shared defaults and locking for the workbench's presentation directories."""
from __future__ import annotations

import fcntl
import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from functools import cache
from pathlib import Path

from src.utils.paths import GEN_OUTPUT_ROOT, STATIC_ROOT


def default_folder_id(parts: list[str]) -> str | None:
    return "default:" + json.dumps(parts, ensure_ascii=False, separators=(",", ":")) if parts else None


@cache
def _folder_rules() -> dict:
    return json.loads((STATIC_ROOT / "benchmark-folder-rules.json").read_text(encoding="utf-8"))


def benchmark_folder_path(name: str, task_types: list[str]) -> list[str]:
    rules = _folder_rules()
    family = re.sub(r"_v\d+$", "", name, flags=re.IGNORECASE)
    if family in rules["benchmarkFolders"]:
        return rules["benchmarkFolders"][family]
    task_folders = rules["taskFolders"]
    folders = {task_folders.get(task, task) for task in task_types}
    task_folder = "多任务" if len(folders) > 1 else next(iter(folders), "其他")
    return [task_folder] if family == name else [task_folder, family]


@contextmanager
def directory_lock(root: Path, name: str = "benchmark") -> Iterator[None]:
    root.mkdir(parents=True, exist_ok=True)
    with (root / f"{name}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


@contextmanager
def publish_result(directory: Path) -> Iterator[None]:
    # Serialize completion with directory edits in the main workbench.
    if directory.resolve().is_relative_to(GEN_OUTPUT_ROOT.resolve()):
        with directory_lock(GEN_OUTPUT_ROOT.parent / ".folder-organizer"):
            yield
    else:
        yield
