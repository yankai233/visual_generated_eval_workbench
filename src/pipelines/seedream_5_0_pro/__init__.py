from ..seedream_adapter import SeedreamPipeline


class Seedream50ProPipeline(SeedreamPipeline):
    pipeline_name = "seedream_5_0_pro"
    display_name = "Seedream 5.0 Pro"


PIPELINE_CLASS = Seedream50ProPipeline
