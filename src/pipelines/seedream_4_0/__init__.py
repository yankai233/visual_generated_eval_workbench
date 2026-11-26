from ..seedream_adapter import SeedreamPipeline


class Seedream40Pipeline(SeedreamPipeline):
    pipeline_name = "seedream_4_0"
    display_name = "Seedream 4.0"
    max_reference_images = 14


PIPELINE_CLASS = Seedream40Pipeline
