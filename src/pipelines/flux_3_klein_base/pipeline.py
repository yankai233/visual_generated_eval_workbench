from src.pipelines.diffusers_adapter import DiffusersPipelineAdapter


class Flux3KleinBaseWorkbenchPipeline(DiffusersPipelineAdapter):
    pipeline_name = "flux_3_klein_base"
    pipeline_group = "FLUX"
    display_name = "FLUX.3 Image Klein Base"
    description = "FLUX.3 开源基础模型，覆盖文生图、单图编辑和多参考图生成。"
    supported_tasks = ("T2I", "TI2I", "MultiReference")
    parameter_size = "5.6B 图像 Transformer"
    max_reference_images = 10
    reference_limit_note = "最多 10 张参考图；当前配置不加载独立 Prompt Upsampler"
    supported_devices = ("cuda", "cpu")
    diffusers_class_name = "ModularPipeline"
    modular_pipeline = True
    modular_feature_blocks = {"prompt_upsampling": "prompt_upsampler"}
    modular_required_components = ("text_encoder", "tokenizer", "transformer", "vae")
    modular_feature_components = {
        "prompt_upsampling": ("prompt_upsampler", "prompt_upsampler_processor")
    }
    dependency_requirements = {
        "torch": "2.4",
        "diffusers": "0.41.0.dev0",
        "transformers": "5.17",
    }

    @classmethod
    def modular_component_load_kwargs(cls, config):
        return {"fix_mistral_regex": {"tokenizer": True}}

    def _build_kwargs(self, request, progress_callback, control):
        kwargs = super()._build_kwargs(request, progress_callback, control)
        image = kwargs.get("image")
        self._uses_native_reference_size = (
            request.task_type == "TI2I" and getattr(image, "size", None) == (request.width, request.height)
        )
        if self._uses_native_reference_size:
            # The native single-reference path reflect-pads to the latent grid,
            # then crops the decoded result back to the reference dimensions.
            # Passing explicit dimensions disables that path and rejects e.g. 1600x1068.
            kwargs.pop("width", None)
            kwargs.pop("height", None)
        return kwargs

    def __call__(self, request, *, progress_callback=None, control=None):
        result = super().__call__(request, progress_callback=progress_callback, control=control)
        result.metadata["requested_size"] = [request.width, request.height]
        result.metadata["output_sizes"] = [list(image.size) for image in result.images]
        result.metadata["size_protocol"] = (
            "native-reference-pad-crop-v1" if self._uses_native_reference_size else "explicit-size"
        )
        return result
