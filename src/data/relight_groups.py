"""Display grouping only; stored benchmark names and case identities stay unchanged."""

RELIGHT_SOURCE = "task:relight"
SINGLE_SOURCE = "task:ic-bench-single"
BACKGROUND_SOURCE = "task:ic-light-background"
VIDEO_SOURCE = "task:livelight-video"
TASK_LABELS = {SINGLE_SOURCE: "ic-bench-单图", BACKGROUND_SOURCE: "ic-light-背景重打光", VIDEO_SOURCE: "LiveLight 视频"}
BACKGROUND_GROUP = "relighting_background_v1"
BACKGROUND_DATASETS = {"ic_light_official_fbc", "ic_light_real_backgrounds", "ic_light_real_portraits_fbc"}
BACKGROUND_DATASETS.add("ic_light_background_showcase")
RELIGHT_DATASETS = {
    "ic_light_direction_showcase": ("ic_light_direction_showcase", "四方向实验", "IC-Light · 无背景／四方向"),
    "ic_light_background_showcase": ("ic_light_background_showcase", "四背景实验", "IC-Light · 有背景／四背景"),
    "livelight_night_showcase": ("livelight_night_showcase", "夜景光源实验", "LiveLight · 夜景光源位置与颜色"),
    "ic_light_official_fc": ("ic_light", "IC-Light", "官方样例 · 单图重打光"),
    "ic_light_official_fbc": ("ic_light", "IC-Light", "官方样例 · 前景＋背景"),
    "ic_light_real_mit": ("ic_light", "IC-Light", "MIT · 真实室内场景"),
    "ic_light_real_wildrelight": ("ic_light", "IC-Light", "WildRelight · 真实室外场景"),
    "ic_light_real_backgrounds": ("ic_light", "IC-Light", "真实背景组合"),
    "ic_light_real_portraits_fbc": ("ic_light", "IC-Light", "真实人像＋背景"),
    "relighting_direction_v1": ("relighting_direction_v1", "光照方向", "光照方向"),
    "relighting_color_v1": ("relighting_color_v1", "光照颜色", "光照颜色"),
    "relighting_intensity_v1": ("relighting_intensity_v1", "光照强度", "光照强度"),
}


def comparison_group(source: str, task_type: str) -> dict[str, str]:
    if task_type == "LightGuidedVideoRelighting":
        return {"comparison_source": VIDEO_SOURCE, "subset_group": source, "subset_group_label": "自定义", "source_label": "视频重打光"}
    name = source.removeprefix("benchmark:")
    metadata = RELIGHT_DATASETS.get(name)
    if metadata or task_type in {"Relighting", "LightGuidedRelighting", "LightGuidedVideoRelighting", "BackgroundRelighting"}:
        group, group_label, label = metadata or (
            source, "自定义" if source == "users" else name,
            "自定义" if source == "users" else name,
        )
        task_source = BACKGROUND_SOURCE if name in BACKGROUND_DATASETS or task_type == "BackgroundRelighting" else SINGLE_SOURCE
        return {"comparison_source": task_source, "subset_group": group,
                "subset_group_label": group_label, "source_label": label}
    return {"comparison_source": source, "subset_group": "", "subset_group_label": "",
            "source_label": "自定义" if source == "users" else name}
