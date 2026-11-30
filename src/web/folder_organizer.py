"""Persist presentation folders independently of dataset and result paths."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from src.data.benchmark_loader import BenchmarkError, load_benchmark
from src.data.directory_paths import benchmark_folder_path, default_folder_id, directory_lock
from src.data.result_catalog import ResultCatalog
from src.data.sample_identity import atomic_json


DirectoryScope = Literal["benchmark", "results", "canvas"]


class FolderItem(BaseModel):
    kind: Literal["folder", "entry"]
    id: str = Field(default="", max_length=2048)
    label: str = Field(default="", max_length=120)


class FolderEdit(FolderItem):
    action: Literal["create", "rename", "move"]
    parent: str | None = Field(default=None, max_length=2048)


class FolderBatchEdit(BaseModel):
    action: Literal["move", "delete", "restore"]
    items: list[FolderItem] = Field(min_length=1)
    parent: str | None = Field(default=None, max_length=2048)


def default_folder(folder_id: str) -> dict:
    try:
        if not folder_id.startswith("default:"):
            raise ValueError
        parts = json.loads(folder_id.removeprefix("default:"))
        if not isinstance(parts, list) or not parts or any(not isinstance(part, str) or not part.strip() for part in parts):
            raise ValueError
    except ValueError as exc:
        raise ValueError("目标文件夹不存在") from exc
    return {"parent": default_folder_id(parts[:-1]), "label": parts[-1]}


def read_directory(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"folders": {}, "entries": {}}


def update_directory(directory: dict, edit: FolderEdit) -> str:
    folders, entries = directory["folders"], directory["entries"]

    def folder(folder_id):
        return folders[folder_id] if folder_id in folders else default_folder(folder_id)

    target = edit.id
    label = edit.label.strip()
    if edit.action in {"create", "rename"} and not label:
        raise ValueError("名称不能为空")
    if edit.action in {"create", "move"} and edit.parent is not None:
        parent = edit.parent
        seen = set()
        while parent is not None:
            if (edit.kind == "folder" and parent == target) or parent in seen:
                raise ValueError("文件夹不能移动到自身或子文件夹")
            seen.add(parent)
            ancestor = folder(parent)
            if ancestor.get("deleted"):
                raise ValueError("目标文件夹已删除")
            parent = ancestor["parent"]

    if edit.action == "create":
        if edit.kind != "folder":
            raise ValueError("只能新建文件夹")
        target = uuid4().hex
        folders[target] = {"parent": edit.parent, "label": label}
    elif not target:
        raise ValueError("缺少要操作的项目")
    elif edit.kind == "folder":
        original = folder(target)
        folders[target] = {**original, **({"label": label} if edit.action == "rename" else {"parent": edit.parent})}
    else:
        entries.setdefault(target, {})["label" if edit.action == "rename" else "parent"] = (
            label if edit.action == "rename" else edit.parent
        )
    return target


def update_items(directory: dict, edit: FolderBatchEdit) -> None:
    for item in edit.items:
        if not item.id:
            raise ValueError("缺少要操作的项目")
        if edit.action == "move":
            update_directory(directory, FolderEdit(action="move", parent=edit.parent, **item.model_dump()))
            continue
        collection = directory["folders" if item.kind == "folder" else "entries"]
        record = collection.get(item.id)
        if edit.action == "delete":
            if record is None:
                record = default_folder(item.id) if item.kind == "folder" else {}
                collection[item.id] = record
            record["deleted"] = True
            if item.kind == "entry":
                record["trash_label"] = item.label.strip()
        elif record is not None:
            record.pop("deleted", None)
            record.pop("trash_label", None)
            if not record:
                del collection[item.id]


def _source_key(source: str) -> str:
    if source.startswith("task:"):
        return source.removeprefix("task:").replace("-", "_")
    return source.removeprefix("benchmark:")


def _folder_path(directory: dict, parent: str | None) -> list[str]:
    path = []
    while parent is not None:
        folder = directory["folders"].get(parent) or default_folder(parent)
        path.append(folder["label"])
        parent = folder["parent"]
    return path[::-1]


def _ensure_result_path(directory: dict, path: list[str]) -> str | None:
    parent = None
    folders = directory["folders"]
    for depth, label in enumerate(path, start=1):
        existing = next((key for key, folder in folders.items()
                         if folder["parent"] == parent and folder["label"] == label and not folder.get("deleted")), None)
        if existing is None:
            existing = default_folder_id(path[:depth])
            if existing in folders:
                existing = uuid4().hex
            folders[existing] = {"parent": parent, "label": label}
        parent = existing
    return parent


def _benchmark_parent(catalog: ResultCatalog, directory: dict, name: str, task_types: list[str]) -> str | None:
    entry = directory["entries"].get(name, {})
    if "parent" in entry:
        return entry["parent"]
    if (catalog.benchmark_root / name).is_dir():
        try:
            task_types = [sample.task_type for sample in load_benchmark(catalog.benchmark_root, name)]
        except BenchmarkError:
            pass
    return default_folder_id(benchmark_folder_path(name, task_types))


def sync_result_directory(root: Path, catalog: ResultCatalog) -> dict:
    """Capture each saved source's folder once. Call with the benchmark lock held."""
    path = root / "results.json"
    benchmark = read_directory(root / "benchmark.json")
    sources = {_source_key(source["id"]): source["task_types"] for source in catalog.catalog()["sources"]}
    creating = not path.exists()
    if creating:
        # The old directory was shared. Keep its layout for sources that already have results.
        legacy_keys = {*sources, "auto_relight_comparison"}
        directory = {"folders": dict(benchmark["folders"]), "entries": {
            name: dict(entry) for name, entry in benchmark["entries"].items() if name in legacy_keys
        }}
    else:
        directory = read_directory(path)
    changed = creating
    for name, task_types in sources.items():
        entry = directory["entries"].setdefault(name, {})
        if "parent" in entry:
            continue
        if creating:
            parent = entry["parent"] = default_folder_id(benchmark_folder_path(name, task_types))
            # Preserve the existing tree and its implicit folders during the migration.
            while parent is not None and parent not in directory["folders"]:
                folder = default_folder(parent)
                directory["folders"][parent] = folder
                parent = folder["parent"]
        else:
            benchmark_parent = _benchmark_parent(catalog, benchmark, name, task_types)
            entry["parent"] = _ensure_result_path(directory, _folder_path(benchmark, benchmark_parent))
        changed = True
    if changed:
        atomic_json(path, directory)
    return directory


def folder_organizer_router(root: Path, catalog: ResultCatalog | None = None) -> APIRouter:
    router = APIRouter()

    @router.get("/api/folder-organizer/{scope}")
    def read(scope: DirectoryScope):
        if scope == "results" and catalog is not None:
            with directory_lock(root):
                return sync_result_directory(root, catalog)
        return read_directory(root / f"{scope}.json")

    @router.post("/api/folder-organizer/{scope}")
    def edit_directory(scope: DirectoryScope, payload: FolderEdit | FolderBatchEdit):
        path = root / f"{scope}.json"
        with directory_lock(root, "canvas" if scope == "canvas" else "benchmark"):
            if scope != "canvas" and catalog is not None:
                results = sync_result_directory(root, catalog)
            directory = results if scope == "results" and catalog is not None else read_directory(path)
            try:
                if isinstance(payload, FolderBatchEdit):
                    update_items(directory, payload)
                    target = None
                else:
                    target = update_directory(directory, payload)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
            atomic_json(path, directory)
        return {"directory": directory, "target": target}

    return router
