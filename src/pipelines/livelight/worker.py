"""Executed in conda relight; workbench and LiveLight never share imports."""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import sys
import time
import traceback
from pathlib import Path

PROTOCOL = sys.stdout


def emit(message):
    PROTOCOL.write("WORKBENCH_JSON " + json.dumps(message) + "\n")
    PROTOCOL.flush()


class Worker:
    def __init__(self, config, device):
        self.config, self.device = config, device
        for key in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_HUB_DISABLE_TELEMETRY"):
            os.environ[key] = "1"
        sys.path.insert(0, str(config["research_path"]))
        import torch
        torch.set_num_threads(int(config.get("cpu_threads", 4)))
        from pipeline.image import ImagePipeline
        sys.path.insert(0, str(config["ppd_root"]))
        from ppd.models.ppd import PixelPerfectDepth
        started = time.monotonic()
        self.depth_model = PixelPerfectDepth(semantics_model="DA2",
            semantics_pth=config["depth_encoder"], sampling_steps=4)
        state = torch.load(config["ppd_checkpoint"], map_location="cpu", weights_only=True)
        result = self.depth_model.load_state_dict(state, strict=False)
        if result.unexpected_keys or any(not k.startswith("sem_encoder.") for k in result.missing_keys):
            raise RuntimeError(f"PPD checkpoint mismatch: {result}")
        del state
        self.depth_model.eval().requires_grad_(False).to("cpu")
        self.pipeline = ImagePipeline.from_pretrained(config["train_config"], config["checkpoint_dir"],
            device=device, cpu_offload=bool(config.get("cpu_offload", True)),
            use_xformers=bool(config.get("use_xformers", True)))
        self.load_seconds = time.monotonic() - started
        self.cache = Path(config["depth_cache"])
        self.cache.mkdir(parents=True, exist_ok=True)
        self.depth_identity = {
            key: {"path": str(Path(config[key]).resolve()), "size": Path(config[key]).stat().st_size,
                  "mtime_ns": Path(config[key]).stat().st_mtime_ns}
            for key in ("ppd_checkpoint", "depth_encoder")}

    def generate(self, request):
        import numpy as np
        import torch
        import torch.nn.functional as F
        from PIL import Image
        with Image.open(request["input_image"]) as opened:
            source = opened.convert("RGB").copy()
        resized = source.resize((request["width"], request["height"]), Image.Resampling.BILINEAR)
        key = hashlib.sha256(resized.tobytes() + json.dumps({
            "size": resized.size, "models": self.depth_identity, "seed": 666,
            "sampling_steps": 4, "version": 1}, sort_keys=True).encode()).hexdigest()
        depth_path = self.cache / f"{key}.npy"
        started = time.monotonic()
        cached = depth_path.is_file()
        if cached:
            depth = np.load(depth_path)
        else:
            self.pipeline.offload()
            self.depth_model.to(self.device)
            try:
                with torch.inference_mode(), torch.random.fork_rng(devices=[torch.device(self.device)]):
                    torch.manual_seed(666)
                    # PPD's public infer_image accepts OpenCV BGR input.
                    depth, _ = self.depth_model.infer_image(np.asarray(resized)[:, :, ::-1].copy())
                    depth = F.interpolate(depth.float(), size=(request["height"], request["width"]),
                        mode="bilinear", align_corners=False)[0, 0].cpu().numpy()
                if not np.isfinite(depth).all():
                    raise RuntimeError("PPD returned non-finite depth")
                temporary = depth_path.with_suffix(f".{os.getpid()}.tmp")
                with temporary.open("wb") as output:
                    np.save(output, depth.astype(np.float32))
                temporary.replace(depth_path)
            finally:
                self.depth_model.to("cpu")
                torch.cuda.empty_cache()
        depth_seconds = time.monotonic() - started
        started = time.monotonic()
        image, metadata = self.pipeline(source, depth, light=request["light"],
            width=request["width"], height=request["height"], seed=request["seed"],
            num_inference_steps=request["num_inference_steps"],
            timesteps=self.config.get("timesteps", [999, 666, 333, 0]))
        torch.cuda.synchronize(self.device)
        metadata.update(depth_cache_hit=cached, depth_path=str(depth_path),
            depth_seconds=depth_seconds, relight_seconds=time.monotonic() - started,
            model_load_seconds=self.load_seconds, depth_model_identity=self.depth_identity,
            timing_scope="inference including preprocessing, depth cache lookup/prediction and CPU offload; excludes initial model loading")
        image.save(request["output"])
        return {"type": "result", "output": request["output"], "metadata": metadata}


def main():
    worker = None
    for line in sys.stdin:
        try:
            message = json.loads(line)
            with contextlib.redirect_stdout(sys.stderr):
                if message["type"] == "initialize":
                    worker = Worker(message["config"], message["device"])
                    result = {"type": "ready", "ok": True}
                elif message["type"] == "generate" and worker is not None:
                    result = worker.generate(message["request"])
                else:
                    raise ValueError("Unexpected worker request")
            emit(result)
        except Exception as exc:
            traceback.print_exc(file=sys.stderr)
            emit({"type": "error", "error": f"{type(exc).__name__}: {exc}"})


if __name__ == "__main__":
    main()
