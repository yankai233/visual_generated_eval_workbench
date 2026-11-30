"""Pretranslate existing workbench display text without editing saved data."""
import asyncio

from src.data.benchmark_loader import list_benchmarks, load_benchmark
from src.tools.display_translation import DisplayTranslations, cache_path
from src.tools.display_translation_sources import collect_display_texts
from src.utils.paths import BENCHMARK_ROOT, GEN_OUTPUT_ROOT, OUTPUT_ROOT


async def main():
    translation = DisplayTranslations(cache_path(OUTPUT_ROOT))
    for entry in list_benchmarks(BENCHMARK_ROOT):
        if entry.get("error"):
            print(f"跳过不可读取的 Benchmark {entry['name']}", flush=True)
    texts = collect_display_texts(BENCHMARK_ROOT, GEN_OUTPUT_ROOT, OUTPUT_ROOT / "canvas")
    size = 48
    try:
        for start in range(0, len(texts), size):
            await translation.translate(texts[start:start + size])
            print(f"已处理 {min(start + size, len(texts))}/{len(texts)}", flush=True)
        cached = translation.cached(texts)
        missing = [text for text in texts if text not in cached]
        if missing:
            await translation.translate(missing)
        count = len(translation.cached(texts))
        print(f"已缓存 {count}/{len(texts)} 条中文译文", flush=True)
    finally:
        await translation.close()


if __name__ == "__main__":
    asyncio.run(main())
