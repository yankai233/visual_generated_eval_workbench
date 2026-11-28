"""Explicitly opt each comparison task and benchmark into its metric suite."""

from dataclasses import dataclass


@dataclass(frozen=True)
class EvaluationTask:
    label: str
    benchmarks: dict[str, str]  # Dataset directory -> display label, first is the default
    metrics: tuple[str, ...]
    recorded_metrics: tuple[str, ...] = ()


# Each column describes the raw score. Hist-M is stored as a fraction.
METRICS = {
    "musiq": ("MUSIQ ↑", 2),
    "liqe": ("LIQE ↑", 3),
    "nima": ("NIMA ↑", 3),
    "laion": ("LAION ↑", 3),
    "q_align": ("Q-Align ↑", 3),
    "l1": ("L1 ↓", 3),
    "psnr": ("PSNR ↑ (dB)", 2),
    "ssim": ("SSIM ↑", 3),
    "lpips": ("LPIPS ↓", 3),
    "dists": ("DISTS ↓", 3),
    "dino": ("DINO ↑", 3),
    "clip": ("CLIP ↑", 3),
    "hist_m": ("Hist-M ↑", 2),
    "fid": ("FID ↓", 2),
    "td": ("TD ↓", 3),
    "gmsd": ("GMSD ↓", 3),
    "gmsd_target": ("GMSD 对目标图 ↓", 3),
    "api_wait_seconds": ("单张生成等待（秒） ↓", 2),
}

TASKS = {
    "benchmark:auto_relight_s": EvaluationTask(
        label="单图自动重打光",
        benchmarks={
            "auto_relight_s": "auto_relight_s",
            "auto_relight_test_prompt": "auto_relight_test_prompt",
        },
        metrics=(
            "musiq", "liqe", "nima", "laion", "q_align",
            "l1", "psnr", "ssim", "lpips", "dists", "dino", "clip", "hist_m", "fid",
            "td", "gmsd",
        ),
        recorded_metrics=("api_wait_seconds",),
    ),
}
