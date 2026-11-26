from ..seedream_adapter import SeedreamPipeline


class Seedream55Pipeline(SeedreamPipeline):
    pipeline_name = "seedream_5_5"
    display_name = "Seedream 5.5"


PIPELINE_CLASS = Seedream55Pipeline
