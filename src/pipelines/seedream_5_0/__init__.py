from ..seedream_adapter import SeedreamPipeline


class Seedream50Pipeline(SeedreamPipeline):
    pipeline_name = "seedream_5_0"
    display_name = "Seedream 5.0 (Lite)"
    max_reference_images = 14


PIPELINE_CLASS = Seedream50Pipeline
