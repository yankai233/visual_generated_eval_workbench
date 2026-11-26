"""JSON-line worker run with the relight environment, not the workbench's Diffusers."""
from __future__ import annotations

import argparse
import contextlib
import importlib
import json
import os
import sys
import traceback
from pathlib import Path


def emit(message):
    print("WORKBENCH_JSON " + json.dumps(message, ensure_ascii=False), flush=True)


class ICLightBridge:
    def __init__(self, config, device, mode):
        if not device.startswith("cuda"):
            raise ValueError("IC-Light requires CUDA")
        if config.get("cpu_offload", False):
            raise ValueError("IC-Light cpu_offload is not implemented")
        self.config, self.mode = config, mode
        repo = Path(config["repo_path"]).expanduser().resolve()
        os.environ.update({
            "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
            "GRADIO_ANALYTICS_ENABLED": "False",
            "ICLIGHT_BASE_MODEL": str(config["base_model_path"]),
            "ICLIGHT_TEXT_ENCODER": str(config["text_encoder_path"]),
            "ICLIGHT_RMBG_MODEL": str(config["rmbg_model_path"]),
            "ICLIGHT_CHECKPOINT": str(config["checkpoint"]),
            "GRADIO_TEMP_DIR": str(Path(config.get("cache_dir", repo / "../../output/cache/gradio/IC-Light-workbench")).resolve()),
        })
        sys.path.insert(0, str(repo))
        import torch
        torch.cuda.set_device(device)
        self.torch = torch
        # Importing the upstream demo loads its models but its main guard prevents UI startup.
        with contextlib.redirect_stdout(sys.stderr):
            self.backend = importlib.import_module("gradio_demo_bg" if mode == "fbc" else "gradio_demo")

    def generate(self, request):
        import numpy as np
        from PIL import Image, ImageOps
        params = dict(self.config.get("inference", {}))
        params.update(request.get("extra", {}).get("ic_light", {}))
        paths = request["input_images"]
        expected = 2 if self.mode == "fbc" else 1
        if len(paths) != expected:
            raise ValueError(f"IC-Light {self.mode} requires {expected} input image(s)")
        images = []
        for path in paths:
            with Image.open(path) as opened:
                images.append(np.asarray(ImageOps.exif_transpose(opened).convert("RGB")))
        width, height = int(request["width"]), int(request["height"])
        if width % 64 or height % 64:
            raise ValueError("IC-Light width and height must be multiples of 64")
        steps = int(request["num_inference_steps"])
        highres_scale = float(params.get("highres_scale", 1.0))
        highres_denoise = float(params.get("highres_denoise", 0.5))
        lowres_denoise = float(params.get("lowres_denoise", 0.9))
        if not 1 <= highres_scale <= 3 or not 0 < highres_denoise <= 1 or not 0 < lowres_denoise <= 1:
            raise ValueError("Invalid IC-Light refinement settings")
        source = str(params.get("light_source", "Use Background Image" if self.mode == "fbc" else "None"))
        valid = {item.value for item in self.backend.BGSource}
        if source not in valid:
            raise ValueError(f"Invalid light_source {source!r}; choices: {sorted(valid)}")
        remove_background = params.get("remove_background", True)
        if not isinstance(remove_background, bool):
            raise ValueError("remove_background must be a boolean")
        negative = request.get("negative_prompt") or str(params.get("negative_prompt", "lowres, bad anatomy, cropped, worst quality"))
        prompt = request["prompt"]
        # Official examples keep the exact model-facing English caption even in the Chinese UI.
        if params.get("prompt_en") and prompt in request.get("extra", {}).get("prompts", {}).values():
            prompt = params["prompt_en"]
        cfg = float(params.get("guidance_scale", 7.0 if self.mode == "fbc" else 2.0))
        common = [prompt, width, height, 1, int(request["seed"]), steps,
                  str(params.get("positive_prompt", "best quality")), negative,
                  cfg, highres_scale, highres_denoise]
        # Observe scheduler updates without changing the underlying sampling computation.
        counter = [0]
        planned = steps if self.mode == "fbc" or source == "None" else int(round(steps / lowres_denoise) * lowres_denoise)
        planned += int(round(steps / highres_denoise) * highres_denoise)
        scheduler = self.backend.t2i_pipe.scheduler
        original_step = scheduler.step
        def observed_step(*args, **kwargs):
            result = original_step(*args, **kwargs)
            counter[0] += 1
            emit({"type": "progress", "step": counter[0], "total": max(planned, counter[0])})
            return result
        scheduler.step = observed_step
        try:
            with self.torch.inference_mode():
                if self.mode == "fc":
                    if remove_background:
                        _, outputs = self.backend.process_relight(images[0], *common, lowres_denoise, source)
                    else:
                        outputs = self.backend.process(images[0], *common, lowres_denoise, source)
                elif remove_background:
                    outputs = self.backend.process_relight(images[0], images[1], *common, source)[:-2]
                else:
                    pixels, _ = self.backend.process(images[0], images[1], *common, source)
                    outputs = [(x * 255).clip(0, 255).astype(np.uint8) for x in pixels]
            self.torch.cuda.synchronize()
            output = Path(request["output"])
            output.parent.mkdir(parents=True, exist_ok=True)
            image = Image.fromarray(outputs[0])
            image.save(output)
            return {"type": "result", "output": str(output), "metadata": {
                "mode": self.mode, "seed": request["seed"], "effective_prompt": prompt,
                "light_source": source, "remove_background": remove_background,
                "highres_scale": highres_scale, "guidance_scale": cfg,
                "highres_denoise": highres_denoise, "lowres_denoise": lowres_denoise,
                "denoising_updates": counter[0], "output_size": list(image.size),
                "checkpoint": self.config["checkpoint"],
                "checkpoint_load_report": self.backend.checkpoint_load_report,
                "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
                "torch_version": self.torch.__version__,
                "input_roles": ["foreground", "background"] if self.mode == "fbc" else ["source"],
            }}
        finally:
            scheduler.step = original_step
            self.torch.cuda.empty_cache()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--method", choices=["ic_light_fc", "ic_light_fbc"], required=True)
    args = parser.parse_args()
    bridge = None
    for line in sys.stdin:
        try:
            message = json.loads(line)
            if message["type"] == "initialize":
                bridge = ICLightBridge(message["config"], message["device"], args.method.removeprefix("ic_light_"))
                emit({"type": "ready", "ok": True})
            elif message["type"] == "generate":
                if bridge is None:
                    raise RuntimeError("IC-Light bridge was not initialized")
                emit(bridge.generate(message["request"]))
            else:
                raise ValueError("Unsupported bridge command")
        except Exception as exc:
            emit({"type": "error", "error": f"{type(exc).__name__}: {exc}\n{traceback.format_exc()[-3000:]}"})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
