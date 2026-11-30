from __future__ import annotations

import filecmp
import hashlib
import json
import math
import re
import threading
from pathlib import Path
from typing import Any
from urllib.parse import quote

from src.data.sample_identity import atomic_json, input_identity, normalized_text
from src.data.relight_groups import RELIGHT_SOURCE, BACKGROUND_GROUP, BACKGROUND_DATASETS, TASK_LABELS, comparison_group
from src.tools.display_translation import result_prompt_text


def read_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def editing_mode(config_name: str, comparison: dict[str, Any]) -> str | None:
    mode = comparison.get("editing_mode")
    if mode in ("direct_prompt", "vlm_planned"):
        return mode
    if re.fullmatch(r"commercial_v\d+_(?:agent|vlm)_(?:once|review)", config_name):
        return "vlm_planned"
    if re.fullmatch(r"commercial_v\d+(?:_e2e)?", config_name):
        return "direct_prompt"
    return None


def prompt_version(config_name: str) -> int | None:
    match = re.match(r"(?:commercial_)?v(\d{1,4})(?=$|[_ ])", config_name, re.IGNORECASE)
    return int(match[1]) if match else None


class ResultCatalog:
    def __init__(self, root: Path, benchmark_root: Path) -> None:
        self.root = root.resolve()
        self.output_root = self.root.parent
        self.benchmark_root = benchmark_root.resolve()
        self.groups_path = self.root / ".comparison" / "groups.json"
        self._lock = threading.RLock()

    def _url(self, path: Path) -> str | None:
        resolved = path.resolve()
        if not resolved.is_file():
            return None
        for root, prefix in ((self.output_root, "/files/output/"), (self.benchmark_root, "/files/benchmarks/")):
            try:
                return prefix + quote(resolved.relative_to(root).as_posix(), safe="/")
            except ValueError:
                continue
        return None

    def records(self, source: str | None = None, derive_benchmark_identity: bool = True, *,
                related_sources: frozenset[str] = frozenset()) -> list[dict[str, Any]]:
        with self._lock:
            groups = read_object(self.groups_path)
        records = []
        for path in sorted(self.root.glob("*/*/*/result.json")):
            directory = path.parent
            relative = directory.relative_to(self.root)
            if relative.parts[0].startswith("."):
                continue
            result = read_object(path)
            if result.get("status") != "completed":
                continue
            request = read_object(directory / "request.json")
            comparison = request.get("comparison") or result.get("comparison") or {}
            if not isinstance(comparison, dict):
                comparison = {}
            pipeline, benchmark, _ = relative.parts
            record_id = relative.as_posix()
            record_source = comparison.get("source") or ("users" if benchmark == "users" else f"benchmark:{benchmark}")
            display_group = comparison_group(record_source, request.get("task_type", "T2I"))
            # Legacy benchmark URLs remain usable, while task views collect all methods.
            if source and record_source not in related_sources and source != display_group["comparison_source"] and not (source.startswith("benchmark:") and source == record_source) and not (source == RELIGHT_SOURCE and display_group["comparison_source"] in TASK_LABELS):
                continue
            image_paths = []
            for raw in result.get("images", []):
                candidate = Path(str(raw))
                if not candidate.is_file():
                    candidate = directory / candidate.name
                try:
                    candidate.resolve().relative_to(directory.resolve())
                except ValueError:
                    continue
                if candidate.is_file():
                    image_paths.append(candidate)
            if not image_paths:
                image_paths = sorted(directory.glob("generated*.png"))
            image_urls = [url for image in image_paths if (url := self._url(image))]
            if not image_urls:
                continue
            sample_id = str(result.get("sample_id") or request.get("id") or directory.name)
            fingerprint = comparison.get("input_fingerprint")
            if not fingerprint and (record_source == "users" or derive_benchmark_identity) and "task_type" in request and "prompt" in request:
                try:
                    fingerprint = input_identity(request)["fingerprint"]
                except (OSError, ValueError, TypeError):
                    pass
            match_kind = "automatic"
            if record_source != "users":
                case_id = f"{record_source}:{sample_id}"
                label = sample_id
            else:
                if fingerprint:
                    case_id = f"user:{fingerprint}"
                    label = f"自定义 · {fingerprint[:8]}"
                else:
                    case_id = f"legacy:{record_id}"
                    label = f"待分组 · {sample_id}"
                    match_kind = "unresolved"
            automatic_case_id = case_id
            group = groups.get(record_id)
            if record_source == "users" and isinstance(group, str) and group:
                label = group
                case_id = "manual:" + hashlib.sha256(group.encode()).hexdigest()
                match_kind = "manual"
            references = [Path(str(item)) for item in request.get("input_images", [])]
            reference_hashes = []
            manifest_name = comparison.get("input_manifest")
            if manifest_name:
                manifest_path = (self.root / str(manifest_name)).resolve()
                if manifest_path.is_relative_to(self.root):
                    manifest = read_object(manifest_path)
                    references = [self.root / item for item in manifest.get("input_images", [])]
                    hashes = manifest.get("reference_hashes")
                    if isinstance(hashes, list) and all(isinstance(value, str) for value in hashes):
                        reference_hashes = hashes
            reference_urls = [url for item in references if (url := self._url(item))]
            raw_generation_duration = result.get("generation_duration_seconds")
            try:
                generation_duration = float(raw_generation_duration)
                if not math.isfinite(generation_duration) or generation_duration < 0:
                    generation_duration = None
            except (TypeError, ValueError):
                generation_duration = None
            metadata = result.get("metadata")
            agent_review = metadata.get("agent_review") if isinstance(metadata, dict) else None
            config_name = str(result.get("config_name", "default"))
            records.append({
                **display_group,
                "result_id": record_id, "pipeline": pipeline, "source": record_source,
                "config_name": config_name, "editing_mode": editing_mode(config_name, comparison),
                "prompt_version": prompt_version(config_name),
                "run_id": str(result.get("job_id") or directory.name),
                "batch_started_at": str(result.get("batch_started_at") or directory.name.rsplit("-", 1)[-1]),
                "case_id": case_id, "automatic_case_id": automatic_case_id,
                "sample_id": sample_id, "label": label, "match_kind": match_kind,
                "input_fingerprint": fingerprint, "task_type": request.get("task_type", "T2I"),
                **result_prompt_text(request, result), "negative_prompt": request.get("negative_prompt", ""),
                "reference_urls": reference_urls, "image_urls": image_urls,
                "reference_hashes": reference_hashes,
                "video_urls": [url for item in result.get("videos", []) if (url := self._url(Path(item)))],
                "reference_video_urls": [url for item in request.get("input_videos", []) if (url := self._url(Path(item)))],
                "seed": request.get("seed"), "width": request.get("width"), "height": request.get("height"),
                "num_inference_steps": request.get("num_inference_steps"),
                "generation_duration_seconds": generation_duration,
                **({"agent_review": agent_review} if isinstance(agent_review, dict) else {}),
            })
        return sorted(records, key=lambda record: (record["batch_started_at"], record["result_id"]), reverse=True)

    def _comparison_families(self) -> dict[str, dict[str, frozenset[str] | None]]:
        """Read explicit subsets and share only cases with matching source photos."""
        families: dict[str, dict[str, frozenset[str] | None]] = {}
        descriptors = sorted(self.benchmark_root.glob("*/.comparison/subset.json"))
        subset_names = {path.parents[1].name for path in descriptors}
        for descriptor in descriptors:
            link = read_object(descriptor)
            parent_name, samples = link.get("parent"), link.get("samples")
            subset = descriptor.parents[1]
            if (not isinstance(parent_name, str) or not isinstance(samples, list)
                    or not re.fullmatch(r"[\w.-]+", parent_name) or parent_name in {".", ".."}
                    or parent_name in subset_names or subset.resolve().parent != self.benchmark_root):
                continue
            parent = (self.benchmark_root / parent_name).resolve()
            if parent.parent != self.benchmark_root or not parent.is_dir():
                continue
            common = set()
            for sample in samples:
                if not isinstance(sample, str) or not re.fullmatch(r"[\w.-]+", sample) or sample in {".", ".."}:
                    continue
                left = parent / sample / "source_image.png"
                right = subset / sample / "source_image.png"
                if not left.resolve().is_relative_to(parent) or not right.resolve().is_relative_to(subset.resolve()):
                    continue
                try:
                    equal = filecmp.cmp(left, right, shallow=False)
                except OSError:
                    continue
                if equal:
                    common.add(sample)
            if common:
                root_source = f"benchmark:{parent_name}"
                families.setdefault(root_source, {root_source: None})[f"benchmark:{subset.name}"] = frozenset(common)
        return families

    @staticmethod
    def _comparison_records(records, families):
        memberships = {source: family for family in families.values() for source in family}
        for record in records:
            origin, sample = record["source"], record["sample_id"]
            related = memberships.get(origin, {})
            member_cases = related.get(origin)
            if member_cases is not None and sample not in member_cases:
                yield record
                continue
            destinations = [source for source, cases in related.items() if cases is None or sample in cases]
            if len(destinations) <= 1:
                yield record
                continue
            for source in destinations:
                case_id = f"{source}:{sample}"
                yield {
                    **record, **comparison_group(source, record["task_type"]), "source": source,
                    "stored_source": origin, "case_id": case_id, "automatic_case_id": case_id,
                }

    @staticmethod
    def _timing_summary(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Average the newest timed result for each sample and method."""
        latest: dict[tuple[str, str, str], dict[str, Any]] = {}
        for record in records:
            key = (
                record["source"],
                record["pipeline"],
                record["case_id"],
            )
            latest.setdefault(key, record)

        groups: dict[tuple[str, str], list[float]] = {}
        for record in latest.values():
            if record["source"] == "users":
                continue
            duration = record.get("generation_duration_seconds")
            if duration is None:
                continue
            key = (record["source"], record["pipeline"])
            groups.setdefault(key, []).append(float(duration))

        rows = []
        for (source, pipeline), durations in groups.items():
            rows.append(
                {
                    "source": source,
                    "benchmark": "自定义" if source == "users" else source.removeprefix("benchmark:"),
                    "pipeline": pipeline,
                    "sample_count": len(durations),
                    "average_generation_seconds": round(sum(durations) / len(durations), 4),
                }
            )
        return sorted(
            rows,
            key=lambda row: (
                ResultCatalog._natural_key(row["benchmark"]),
                row["pipeline"].casefold(),
            ),
        )

    def catalog(self) -> dict[str, Any]:
        saved = self.records(derive_benchmark_identity=False)
        records = list(self._comparison_records(saved, self._comparison_families()))
        sources = []
        for source in sorted({record["comparison_source"] for record in records}):
            subset = [record for record in records if record["comparison_source"] == source]
            methods = []
            for pipeline in sorted({record["pipeline"] for record in subset}):
                items = [record for record in subset if record["pipeline"] == pipeline]
                runs = {}
                for item in items:
                    runs.setdefault((item["run_id"], item["config_name"], item["editing_mode"]), {
                        "id": item["run_id"], "batch_started_at": item["batch_started_at"],
                        "config_name": item["config_name"], "editing_mode": item["editing_mode"],
                        "prompt_version": item["prompt_version"],
                    })
                methods.append({"pipeline": pipeline, "configs": sorted({item["config_name"] for item in items}), "runs": list(runs.values())})
            datasets = []
            if source in TASK_LABELS:
                for dataset in sorted({record["source"] for record in subset}):
                    items = [record for record in subset if record["source"] == dataset]
                    datasets.append({"id": dataset, "label": items[0]["source_label"],
                                     "group": items[0]["subset_group"], "group_label": items[0]["subset_group_label"],
                                     "sample_count": len({record["case_id"] for record in items})})
            source_entry = {
                "id": source, "label": TASK_LABELS.get(source, "自定义" if source == "users" else source.removeprefix("benchmark:")),
                "sample_count": len({record["case_id"] for record in subset}), "methods": methods,
                "task_types": sorted({record["task_type"] for record in subset if isinstance(record["task_type"], str)}),
                "subsets": datasets,
            }
            benchmark = source.removeprefix("benchmark:")
            if source.startswith("benchmark:") and re.fullmatch(r"[\w-]+", benchmark):
                preset = read_object(self.benchmark_root / benchmark / ".comparison/default-columns.json").get("columns")
                if isinstance(preset, list):
                    available = {(method["pipeline"], config) for method in methods for config in method["configs"]}
                    source_entry["default_columns"] = [
                        {"pipeline": pair[0], "config_name": pair[1]} for column in preset
                        if isinstance(column, dict)
                        and all(isinstance(column.get(key), str) for key in ("pipeline", "config_name"))
                        and (pair := (column["pipeline"], column["config_name"])) in available
                    ][:16]
            sources.append(source_entry)
        return {
            "sources": sources,
            "record_count": len(saved),
            "timing_summary": self._timing_summary(saved),
        }

    def _filtered_records(self, source: str, subset_group: str = "", subset: str = "", *,
                          version: int | None = None, mode: str | None = None) -> list[dict[str, Any]]:
        families = self._comparison_families()
        related = next((frozenset(family) for family in families.values() if source in family), frozenset())
        saved = self.records(source, related_sources=related)
        records = self._comparison_records(saved, families) if related else saved
        return [record for record in records
                if (not related or record["source"] == source)
                and (not subset_group or record["subset_group"] == subset_group
                    or (subset_group == BACKGROUND_GROUP and record["source"].removeprefix("benchmark:") in BACKGROUND_DATASETS))
                and (not subset or record["source"] == subset)
                and (version is None or record["prompt_version"] == version)
                and (mode is None or record["editing_mode"] == mode)]

    def samples(self, source: str, subset_group: str = "", subset: str = "", *,
                version: int | None = None, mode: str | None = None) -> list[dict[str, Any]]:
        samples = {}
        for record in self._filtered_records(source, subset_group, subset, version=version, mode=mode):
            samples.setdefault(record["case_id"], {
                key: record[key] for key in ("case_id", "label", "task_type", "prompt", "prompt_zh", "match_kind", "source", "source_label")
            })
        return sorted(samples.values(), key=lambda row: self._natural_key(row["label"]))

    @staticmethod
    def _natural_key(value: str) -> list:
        return [(0, int(part)) if part.isdigit() else (1, part.lower()) for part in re.split(r"(\d+)", value)]

    def _ground_truth_url(self, source: str, sample_id: str) -> str | None:
        if not source.startswith("benchmark:"):
            return None
        benchmark = (self.benchmark_root / source.removeprefix("benchmark:")).resolve()
        sample = (benchmark / sample_id).resolve()
        if benchmark.parent != self.benchmark_root or sample.parent != benchmark:
            return None
        info = read_object(sample / "info.json")
        extra = info.get("extra")
        extra = extra if isinstance(extra, dict) else {}
        if info.get("has_gt") is False or extra.get("has_ground_truth") is False:
            return None
        target = info.get("target_image")
        if isinstance(target, dict):
            target = target.get("file")
        target = target or extra.get("target_image_path")
        if isinstance(target, str) and target:
            image = (sample / target).resolve()
            if image.is_relative_to(sample):
                return self._url(image)
        return None

    def view(self, payload: dict[str, Any]) -> dict[str, Any]:
        records = self._filtered_records(
            payload["source"], payload.get("subset_group", ""), payload.get("subset", ""),
            version=payload.get("prompt_version"), mode=payload.get("editing_mode"),
        )
        columns = payload["columns"]
        selected_ids = set(payload.get("sample_ids", []))
        query = payload.get("query", "").strip().casefold()
        matches: dict[str, dict[str, list]] = {}
        for index, column in enumerate(columns):
            for record in records:
                if record["pipeline"] != column["pipeline"]:
                    continue
                if column.get("editing_mode") and record["editing_mode"] != column["editing_mode"]:
                    continue
                if column.get("config_name") and record["config_name"] != column["config_name"]:
                    continue
                if column.get("run_id") and record["run_id"] != column["run_id"]:
                    continue
                matches.setdefault(record["case_id"], {}).setdefault(str(index), []).append(record)
        rows = []
        for case_id, cells in matches.items():
            all_items = [item for items in cells.values() for item in items]
            sample = all_items[0]
            if selected_ids and case_id not in selected_ids:
                continue
            if query and not any(query in f"{item['label']} {item['sample_id']} {item['prompt']}".casefold() for item in all_items):
                continue
            if payload.get("only_common") and len(cells) != len(columns):
                continue
            fingerprints = {item["input_fingerprint"] for item in all_items if item["input_fingerprint"]}
            if any("stored_source" in item for item in all_items) and all(item["reference_hashes"] for item in all_items):
                fingerprints = {tuple(item["reference_hashes"]) for item in all_items}
            rows.append({
                "case_id": case_id, "label": sample["label"], "prompt": sample["prompt"], "prompt_zh": sample["prompt_zh"],
                "source": sample["source"], "source_label": sample["source_label"],
                "task_type": sample["task_type"], "match_kind": sample["match_kind"],
                "reference_urls": sample["reference_urls"], "different_inputs": len(fingerprints) > 1,
                "cells": [cells.get(str(index), []) for index in range(len(columns))],
            })
        rows.sort(key=lambda row: self._natural_key(row["label"]))
        total = len(rows)
        page_size = payload.get("page_size", 20)
        page = min(payload.get("page", 1), max(1, (total + page_size - 1) // page_size))
        start = (page - 1) * page_size
        page_rows = rows[start:start + page_size]
        for row in page_rows:
            row["gt_url"] = self._ground_truth_url(row["source"], row["label"])
        return {"rows": page_rows, "total": total, "page": page, "page_size": page_size}

    def set_group(self, result_ids: list[str], name: str | None) -> None:
        available = {record["result_id"] for record in self.records("users")}
        if not result_ids or set(result_ids) - available:
            raise ValueError("请选择有效的自定义生成结果")
        normalized = normalized_text(name) if name is not None else None
        if name is not None and not normalized:
            raise ValueError("分组名称不能为空")
        with self._lock:
            groups = read_object(self.groups_path)
            for result_id in result_ids:
                if normalized is None:
                    groups.pop(result_id, None)
                else:
                    groups[result_id] = normalized
            atomic_json(self.groups_path, groups)
