"""Cache Simplified Chinese display translations separately from generation inputs."""
from __future__ import annotations

import asyncio
import hashlib
import re
import sqlite3
from contextlib import closing
from pathlib import Path

import httpx

from src.tools.translation import translate_text


HAN = re.compile(r"[\u3400-\u9fff]")
ENGLISH_PHRASE = re.compile(r"\b[a-zA-Z]{2,}(?:[ \t]+[a-zA-Z][a-zA-Z'-]*){2}\b")
MAX_TRANSLATION_TEXT = 20000


def cache_path(output_root: Path) -> Path:
    return output_root.parent / "logs" / "display-translations" / "zh.sqlite3"


def needs_translation(text: str) -> bool:
    if not re.search(r"[A-Za-z]{2,}", text):
        return False
    if re.search(r"\.(?:png|jpe?g|webp|gif|svg)$", text.strip(), re.I):
        return False
    if re.fullmatch(r"\*\*[\w.]+(?:、[\w.]+)+\*\*", text.strip()):
        return False
    if HAN.search(text):
        return bool(ENGLISH_PHRASE.search(text))
    return not re.fullmatch(r"[A-Za-z0-9_.:/-]*[0-9_:/][A-Za-z0-9_.:/-]*", text.strip())


def benchmark_prompt_text(sample) -> dict[str, str]:
    prompts = sample.extra.get("prompts")
    prompts = prompts if isinstance(prompts, dict) else {}
    original = prompts.get("en") or sample.prompt
    chinese = next((text for text in (sample.extra.get("display_prompt"), prompts.get("zh"))
                    if isinstance(text, str) and HAN.search(text)), "")
    return {
        "prompt_original": str(original),
        "prompt_zh": chinese,
    }


def result_prompt_text(request: dict, result: dict) -> dict[str, str]:
    metadata = result.get("metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    prompt = request.get("prompt")
    prompt = prompt if isinstance(prompt, str) else ""
    effective = metadata.get("effective_prompt") or metadata.get("generation_prompt")
    extra = request.get("extra")
    prompts = extra.get("prompts") if isinstance(extra, dict) else None
    chinese = prompts.get("zh") if isinstance(prompts, dict) and prompts.get("en") == prompt else ""
    return {"prompt": prompt, "prompt_zh": chinese if isinstance(chinese, str) else "",
            "generation_prompt": effective if isinstance(effective, str) else prompt}


class DisplayTranslations:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.slots = asyncio.Semaphore(6)
        self.pending: dict[str, asyncio.Task[str | None]] = {}
        self.client = httpx.AsyncClient(timeout=12)

    async def close(self) -> None:
        pending = list(self.pending.values())
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        await self.client.aclose()

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path)
        connection.execute("CREATE TABLE IF NOT EXISTS zh (key TEXT PRIMARY KEY, text TEXT NOT NULL)")
        return connection

    @staticmethod
    def _key(text: str) -> str:
        return hashlib.sha256(text.encode()).hexdigest()

    def cached(self, texts: list[str]) -> dict[str, str]:
        if not texts:
            return {}
        keys = {self._key(text): text for text in texts}
        results = {}
        with closing(self._connect()) as db:
            key_list = list(keys)
            for start in range(0, len(keys), 500):
                chunk = key_list[start:start + 500]
                placeholders = ",".join("?" for _ in chunk)
                for key, translated in db.execute(f"SELECT key, text FROM zh WHERE key IN ({placeholders})", chunk):
                    results[keys[key]] = translated
        return results

    async def _translate(self, original: str) -> str | None:
        try:
            remaining, parts = original, []
            async with self.slots:
                while remaining:
                    cut = len(remaining)
                    separator = ""
                    if cut > 3200:
                        match = list(re.finditer(r"\s+", remaining[:3200]))
                        if match and match[-1].start() > 0:
                            cut, separator = match[-1].start(), match[-1].group()
                        else:
                            cut = 3200
                    result = await translate_text(remaining[:cut], "auto", "zh-CN", client=self.client)
                    parts.append(result["text"].strip() + separator)
                    remaining = remaining[cut + len(separator):]
            translated = "".join(parts)
            if translated and HAN.search(translated):
                with closing(self._connect()) as db, db:
                    db.execute("INSERT OR REPLACE INTO zh VALUES (?, ?)", (self._key(original), translated))
                return translated
        except (RuntimeError, sqlite3.Error):
            return None
        return None

    async def translate(self, texts: list[str]) -> list[str | None]:
        originals = list(dict.fromkeys(text for text in texts if len(text) <= MAX_TRANSLATION_TEXT and needs_translation(text)))
        results = self.cached(originals)
        missing = [text for text in originals if text not in results]
        tasks = []
        for text in missing:
            task = self.pending.get(text)
            if task is None:
                task = asyncio.create_task(self._translate(text))
                self.pending[text] = task
                task.add_done_callback(lambda _, value=text: self.pending.pop(value, None))
            tasks.append(asyncio.shield(task))
        results.update(zip(missing, await asyncio.gather(*tasks)))
        return [results.get(text) for text in texts]
