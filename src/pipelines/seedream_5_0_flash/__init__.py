from ..seedream_adapter import SeedreamPipeline


class Seedream50FlashPipeline(SeedreamPipeline):
    pipeline_name = "seedream_5_0_flash"
    display_name = "Seedream 5.0 Flash"


PIPELINE_CLASS = Seedream50FlashPipeline
