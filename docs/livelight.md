> 2026-11-20更新：用户确认第二行改为昏暗无人室内，已替换为bgs/2.webp储物室并重跑4张(512×640)。8张输出均加上SVG展示层，包含XY投影、RGB、Z标尺和移动箭头；原始模型输出保留。原画板revision3。

# 当前周报实验（2026-11-19）

当前可选 Benchmark 为 `livelight_night_showcase`，共8张：室外夜景人物与无人卧室各固定同一原图，依次使用橙、蓝、紫、绿光。坐标为 `(0.78,0.25,0.60)` → `(0.22,0.25,0.60)` → `(0.22,0.75,0.60)` → `(0.22,0.75,1.25)`，强度均为1。物理GPU3、seed42、4步，全部执行成功。输入是已有官方演示素材，不声称为真实拍摄。

[LiveLight 周报画板](http://127.0.0.1:7861/canvas#d496f4fdedcd48b78e5b6728a59c4d4a)。旧方向／颜色／强度集合已从可选列表撤下，下文有关这些集合和原入口的内容仅为历史记录。IC-Light 当前为一个模型入口与两种任务，详见 [IC-Light](ic-light.md)。

# LiveLight 光源引导的重打光

在工作台选择 **LiveLight / default** 和 **光源引导的重打光（位置 / 颜色 / 亮度）**。
使用 Stage-2 reference/denoising/light-guider 权重，默认4步 `[999,666,333,0]`；
不加载 temporal checkpoint、不经过视频窗口。文本仅为样例描述，模型实际接收参考图与数值 MPLI。

任务类型为 `LightGuidedRelighting`，与 IC-Light 的 `Relighting` 单图任务独立。旧 LiveLight 会话刷新时自动迁移任务选择。

## 环境与配置

配置文件：`configs/livelight/default/config.yaml`。
实际模型运行于 `/home/yankai/miniconda3/envs/relight/bin/python`，通过持久 JSON-line
子进程与工作台通信，避免工作台的新 Diffusers 与 LiveLight 的旧版本互相干扰。
每个 worker 只加载一次 PPD 和 LiveLight，连续样本复用模型。
默认 CPU Offload 在编码、参考网络、去噪和解码阶段之间迁移模块，降低 GPU 常驻显存。

## 光照控制

自定义任务的文字说明可留空。选择 LiveLight（自动切换到光源引导的重打光），上传原图，点击原图上方的 **编辑光照**。

- 在原图上点击或拖动灯泡自由调整 X/Y；拖动红色 X、绿色 Y 轴可分别约束左右、上下移动。蓝色 Z 轴沿箭头拖动表示移远、灯泡变小；反向表示移近、灯泡变大。数值和滑条同步更新。
- 图片边缘的手柄会转向内侧保持可操作，X/Y 标签显示正负方向；Z 沿当前箭头始终表示移远。灯泡大小是深度的视觉提示，不改变光源强度。
- Z 控制相对深度：Z=1 与主体参考深度相同，越小越靠近相机。X/Y 为图内归一化坐标，向右/下增大，范围0–1；不是米制世界坐标。
- 支持颜色选择器、HEX颜色输入、白/暖/冷预设，以及亮度滑条和数值输入。
- 亮度实时影响灯泡明暗和光晕，0时熄灭；底部显示亮度读数。亮度不改变灯泡大小或坐标轴几何，大小仍由Z控制。灯泡显示是参数示意，实际重打光效果在生成后查看。
- 灯泡与XYZ轴共用缩放中心，Z变化时整体缩放，三根轴始终连在灯泡的发光中心。
- 拖动中显示当前轴高亮、鼠标旁数值与变化量、底部实时XYZ读数；虚线标记拖动前的位置或大小。松手停止修改，Esc取消整个弹窗，触摸中断/窗口失焦撤销当前手势。
- 方向键微调 X/Y，Shift 加速；PageUp/PageDown 调整 Z。
- **应用光照**保存修改，随后点击**开始生成**；取消或Esc丢弃未应用修改。
- **恢复配置值**读取当前YAML的light默认值，应用后生效。更换配置或修改配置的光照默认值会重新初始化控件。

编辑器只显示原图与光源位置，不伪装实时重光照结果；标记不会画进输入图。
参数在页面刷新和复制工作区时保留；成功上传到服务器的原图也可在刷新后恢复。
IC-Light继续使用原有方向选项。Benchmark模式使用样例已记录的光照，不被自定义编辑器覆盖。

控件的 X/Y/Z 对应 `u/v/z_rel`，实际生成请求保存到 `extra.relighting`：

```json
{"relighting":{"u":0.2,"v":0.5,"z_rel":0.66,"intensity":1.0,"color":[1.0,0.7,0.4]}}
```

优先级为默认值 → YAML light → 兼容旧方向选项 → 样本数值条件（新编辑器提交全部数值）。
切换推理步数需同时修改 `timesteps`；设为 `null` 才采用原生 DDIM 自动时间表。
分辨率需为64的倍数，推荐先用512×512。

## Benchmark

在 Benchmark 列表选择 **ic-bench-单图**，点击“筛选样本”，在下拉框选择“光照方向”“光照颜色”或“光照强度”，点击“仅选当前筛选结果”→“应用并返回”。需要组合多组时，切换子集后用“全选”追加。该入口也包括 IC-Light 单图的官方、MIT、WildRelight 样例；**ic-light-背景重打光**是另一个并列入口。界面不再使用 Relight 父级。原有数据集名称、数值条件与结果路径不变。

| 名称 | 样例数 | 控制变量 |
| --- | --- | --- |
| relighting_direction_v1 | 24 | 左、右、上、下 |
| relighting_color_v1 | 18 | 白、暖橙、冷蓝 |
| relighting_intensity_v1 | 18 | 0.5、1.0、1.5 |

每组包括全身人像、阴影人像、植被雕像、纹理玩偶、动物和反光物体六张公开输入。
原图来自 IC-Light 官方仓库；各目录保存 revision、源图 SHA256、处理图 SHA256、manifest 指纹。
按比例缩放并补灰边至512×512，所有条件 seed=42。它们是无GT视觉检查集，
不是论文正式测试集；不提供PSNR/SSIM/LPIPS-to-GT，不将生成成功当成质量通过。
不同模型的文字、方向或数值条件接口不同，跨模型比较需单独统一协议。

## 计时与产物

工作台 `generation_duration_seconds` 在 Pipeline ready 后开始，排除首次模型加载，
包含该样本预处理、深度预测/读取和 CPU Offload；`duration_seconds` 是更大的工作单元墙钟范围。
metadata 另记录 `model_load_seconds`、`depth_seconds`、`relight_seconds`、`depth_cache_hit`。
PPD 深度缓存在 relighting 项目的 `output/cache/LiveLight/workbench_depth`；键含处理后像素、
分辨率、PPD模型路径/大小/mtime和固定seed。首次与缓存命中耗时应分开解释。
图像、请求、配置和光照参数写入工作台 `output/gen/`，可在结果对比页查看。

## 接入验证（2026-11-19）

- 24项相关CPU测试通过；持久子进程连续推理通过，同种子同条件重复像素一致。
- 平台作业 `45c33e87fda2` 已完成12/12例：方向7、颜色3、强度2；其余48例已注册，可继续选择运行。
- 结果目录：`output/gen/livelight/`；结果对比页选择 **ic-bench-单图**，再选择光照方向、颜色、强度等子集。IC-Light 单图与对应自定义结果也在该任务下，同一测试集同一样本的不同方法结果按行对齐；背景条件结果归入并列的 **ic-light-背景重打光**。
- 每个结果保存实际光照、seed、时间步、checkpoint加载记录和深度缓存信息。
- 完整复现manifest和验证证据：`/home/yankai/work/projects/relighting/logs/livelight-workbench-20261119-01/`。
- 生成时间应读取单例 `result.json` 的 `generation_duration_seconds` 或耗时统计页；作业API的 `duration_seconds` 包含加载阶段，不应冒充纯推理耗时。
- 光照编辑器：15项相关测试通过，真实浏览器拖动与GPU0生成作业 `ff6aca492416` 成功；X=0.78、Y=0.28、Z=0.85、颜色`#66AAFF`、亮度1.25在请求与模型metadata中一致。证据见 `/home/yankai/work/projects/relighting/logs/livelight-controls-20261119-01/`。

- 独立光源引导任务：19项相关检查通过，GPU0真实浏览器作业 `317122bde6aa` 成功；证据 `logs/light-guided-task-20261119-01/`。
