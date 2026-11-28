# Relight 背景重打光 benchmark 入口

用户要求背景重打光也作为一个 benchmark。这里采用已接入的前景＋目标背景条件任务：ic_light_official_fbc（5）、ic_light_real_backgrounds（12）、ic_light_real_portraits_fbc（12），汇总 29 个样本。新增 Relight 下的“背景重打光”可选入口，键 relighting_background_v1；保留 IC-Light 下的原入口，两者指向同一组样本而非复制数据。全选仍为 159，选择集合按原始数据集名称＋ID 去重；生成提交、数据文件、参数及历史结果路径不变。

实现：benchmark-picker.js 给三套数据添加 subset_aliases；benchmark-samples-page.js 按多重分类显示与筛选。relight_groups.py 定义 BACKGROUND_GROUP / BACKGROUND_DATASETS；ResultCatalog 的比较 catalog 给对应数据添加 aliases，view/samples 支持汇总过滤；compare.js 显示相同入口。不是新增下载的独立数据集，也不声称新造了 29 个样本。任务描述与前景匹配背景照明的实际 FBC 接口一致，不保证背景保持不变。

验证：test_iclight_group_browser.py 新增背景入口的 29 例、三子集、重复勾选去重、刷新恢复与真实原始 ID 提交验证；test_comparison.py / test_comparison_browser.py 覆盖结果筛选。生成提交由浏览器测试拦截，不启动 GPU。

部署阶段：已完成。14 项相关测试全部通过；确认无活动生成作业后重启服务，当前 PID 2440573。实际页面验证：背景入口 29 个样本、Relight 总计 159 个不重复样本；结果对比背景入口 3 个已有结果样本。证据为 logs/background-benchmark-20261119-01/verification.json、benchmark.png 和 comparison.png。脚本 logs/background-benchmark-20261119-01/serve.sh；环境 diffusers Python，端口 7861，tmux background-benchmark-20261119-01。日志、PID 和起止/退出记录在同目录。任务记录 /home/yankai/agent/run_task_manager/Complete/background-benchmark-20261119-01.md。无剩余实现与部署事项，服务继续运行；会话结束后不持续监控。
