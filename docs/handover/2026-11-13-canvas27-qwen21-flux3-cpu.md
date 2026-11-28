# 27例画布编辑 CPU 测评交接

## 背景与目标
用户在平台选中 canvas_instruction_edit 的27/427例，要求测试本地 Qwen Image2.1 和 FLUX3，GPU显存不足时使用CPU。实际平台为 /home/yankai/work/projects/visual_generated_eval_workbench，不是Laya Visual Eval Studio。27例对应 VibeEdit showcase，400例VibeBench不在范围；官网输出是展示参考，不是真值。

## 输入与模型
使用manifest既有中文通用提示“遵从图中的画布指令进行编辑”，唯一模型输入为canvas标注图；evaluation_instruction、参考结果和浏览原图不传给生成模型。seed42、28步、原manifest输出尺寸（模型会对齐网格）。Qwen权重 /home/yankai/work/data/models/basemodel/Gen/Qwen-Image-2.1；FLUX权重 /home/yankai/work/data/models/basemodel/Gen/flux-3-image-klein-base，为基础版，不是16步蒸馏版。本轮FLUX沿用平台原始提示词baseline，prompt_upsampling=false；不能宣称官方推荐扩写推理的最佳效果。Qwen true_cfg_scale=1（无负向提示时旧配置4本来也不启用CFG），FLUX guidance=3.5。

## 已完成
读取任务论文、平台代码与模型卡，确认约410GiB可用主存和AVX512 BF16 CPU。定向18项测试通过。共享Diffusers加载器新增按模型声明的CPU执行支持，CPU禁用CUDA offload hooks；Qwen2.1、FLUX3 Base声明CPU支持，新增独立canvas27_cpu配置，保留32线程。FLUX VAE使用float32，其余BF16。scripts/run_canvas27_cpu.py包含真实模型smoke、精确cohort提交和状态/完整性验证。

## 当前阶段与后续
两个模型均已通过2步256小图纯CPU验证（Qwen 8.27秒、FLUX 9.07秒，仅兼容性验证），smoke.exit=0。先执行2步256小图CPU兼容性验证，产物仅在日志目录，不当作测评结果。通过后确认无平台活动任务再重启服务加载代码。随后通过/api/jobs提交27×2 CPU单元，并保存cohort与配置；平台一个CPU worker串行复用模型。跟踪错误、生成进度、解码产物并核对每模型27条，结果应自动进入compare页。

## 文件与状态
任务记录：/home/yankai/agent/run_task_manager/Incomplete/canvas27-qwen21-flux3-cpu-20261113-0051.md
运行目录：/home/yankai/work/projects/visual_generated_eval_workbench/logs/canvas27-qwen21-flux3-cpu-20261113-0051
配置：configs/{qwen_image_2_1,flux_3_klein_base}/canvas27_cpu/config.yaml
正式输出：output/gen/{pipeline}/canvas_instruction_edit/
服务端口7861，tmux visual-generation-workbench。工作树原本已有大量用户修改；本任务未撤销或提交这些修改。

## 监控与恢复
当前由主agent监控；脚本watch每30秒保存job.json，首次推理错误时暂停剩余任务等待排错。tmux并不提供agent自动唤醒；若会话结束需明确记录值守停止。已有job_id.json时禁止重新submit，应查询原任务并watch。完成后验证54图、平台可见和耗时排除加载，更新本交接及管理记录再归档。

更新时间：2026-11-13T00:52:29.483820+08:00

## 正式运行更新
Job 9fe5938c856b已提交，共54条。正式服务在无活动任务时安全重启，PID4153016，tmux visual-generation-workbench。watcher在tmux canvas27_cpu_watch，每30秒记录job.json。CPU选项已补入有GPU时的平台界面。21项定向测试通过。FLUX tokenizer按现有蒸馏版适配器同样设置fix_mistral_regex=True。

真实页面初次检查因恢复运行中job锁定控件而超时；隔离job列表后验证通过，模型元数据和配置仍来自真实bootstrap。CPU选项、配置选择与compare页面均通过，无JS错误。浏览器测试需LD_LIBRARY_PATH=/tmp/chrome-libs/usr/lib/x86_64-linux-gnu；当前21项后端+1项浏览器通过。生成worker PID4153296，不占GPU。主agent等待，监控子agent只读检查任务。

首张原尺寸chair已进入去噪，早期约70秒/步，CPU全量预计很长。保留原尺寸、28步和CPU执行，未降低正式评测分辨率。等待首个完整结果再记录可靠样本耗时。

## 本轮结束时的真实状态
2026-11-13T01:08:33.613625+08:00：正式job仍running，完成0/54、失败0，首张当前11/28步。用户尚未回复低分辨率预览选择，因此维持原尺寸、28步、CPU。推理worker4153296及后台watcher4153814存活。主agent本轮检查结束、只读监控子agent已结束，后台watcher仍每30秒保存进度；不声称agent将自动唤醒。watcher成功会验证每模型27张可读图片并写summary.json/evaluation.exit；首次失败会暂停剩余工作供下次排错。任务未完成，管理记录仍在Incomplete。接手第一步读取job.json并GET /api/jobs/9fe5938c856b；不要重复submit。

## 2026-11-13 12:01 用户询问后的恢复
Qwen27条已全部产出并解码验证。FLUX第一张尺寸1600x1068触发16倍数限制，watcher在09:24自动暂停，后续未自动唤醒agent。已补齐Flux3KleinBase的原尺寸单图分支：省略width/height，使用官方reflect padding与reference_crop，使输出保持原图尺寸；显式改变尺寸的请求维持原行为。新增两项回归，相关13项通过。运行脚本支持只提交FLUX，且汇总耗时改从canonical result.json读取。旧失败job取消，仅重跑FLUX27张，不覆盖或重跑Qwen。恢复目录 /home/yankai/work/projects/visual_generated_eval_workbench/logs/canvas27-qwen21-flux3-cpu-20261113-0051/flux-sizefix-20261113，tmux canvas27_flux_sizefix。新job ID待smoke通过后写job_id.json。当前agent正在跟踪恢复。

### 恢复验证完成（2026-11-13T12:08:12.528994+08:00）
新job cc67c96e2c7b running，FLUX完成0/27、失败0，首张已到1/28去噪步，已通过先前尺寸报错的位置。非整倍数真实测试257x173输出仍为257x173；27个原始benchmark输入均走native padding/crop；相关14项回归通过。Qwen27张完整可解码，未重跑。worker425566、watcher425569，tmux canvas27_flux_sizefix。当前CPU继续32线程、28步、seed42、中文通用指令、FLUX原始提示词baseline。主agent本轮修复检查结束，不声称自动唤醒；后台watcher继续，最终summary.json/attempt.exit是下一次检查重点。若再次报错先读取新job和evaluation.log，不直接重跑Qwen或重复提交整批。
