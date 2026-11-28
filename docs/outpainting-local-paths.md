# Outpainting 本机数据联动

Outpainting 项目默认位置为同级 projects 下的 `szu/Outpainting`：
`/home/yankai/work/projects/szu/Outpainting`。可在启动前设置 `OUTPAINTING_ROOT`。

`src/utils/paths.py` 统一派生 benchmark、历史评测结果和研究代码位置。三种 Outpainting pipeline 的 YAML 和 assets/GenBench 下的描述文件使用显式路径 token，配置加载器/benchmark loader 负责展开。外部环境与模型根目录分别由 `OUTPAINTING_PYTHON`、`OUTPAINTING_MODEL_ROOT` 覆盖。

工作台有三个入口：outpainting_wikiart（800）、outpainting_iconart（6528）、outpainting_iconart_1k（同一批 6528 样本的 1K 版本）。图像直接读取原 benchmark 目录，不复制数据集。

“扩图对比”从 `/home/yankai/work/projects/szu/Outpainting/output/eval` 读取历史结果；工作台新生成并保存的结果仍写到本工作台 `output/gen/{pipeline}/{benchmark}/{样本ID}-{时间戳}/`，自定义样本使用 users。

本次备份没有生成模型权重和旧 Python 环境。数据浏览与历史结果对比可用，ProOut / BlueOut / PQDiff 实际推理仍需补齐预检显示的依赖。ProOut 的 checkpoint 目录只有训练元数据时也会被判为不可用。

完整路径与恢复说明见：`/home/yankai/work/projects/szu/Outpainting/docs/PATHS.md`。

保存格式以代码 writer 为准：工作台样本目录包含 generated.png（多图为 generated_0.png 等）、request.json、result.json、config.yaml。独立 Outpainting 评测目录则为 `{output_dir}/{样本ID}/generated_image.png`，并带 input_image.png、target_image.png 和 info/。工作台的历史扩图对比仍直接索引独立评测目录，保留两者原有布局。

结果元数据中的本机保存路径已补齐，依赖这些元数据的 success.json 哈希已同步修复；完整格式和备份位置见 Outpainting/docs/PATHS.md。
