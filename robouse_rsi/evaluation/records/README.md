# 实验记录读取与分析

`evaluation/records` 读取已保存的实验记录，提供进度、统计、图表和视频。它不启动仿真、不调用模型，也不控制机器人；任务成功和分数使用运行记录中的结果。

| 文件 | 职责 |
| --- | --- |
| `live.py` | 面向实时界面的实验发现、逐文件增量读取和附件路径验证 |
| `training.py` / `training_records.py` / `dataset_paths.py` | 定位独立训练集合，读取精简内部对话记录、LeRobot 帧及界面视图；标准训练入口见 runtime/DATASETS.md |
| `../metrics/token_usage.py` | 正式调用用量去重，以及 SDK 会话累计统计 |
| `conversations.py` | 共享对话配对：输入、输出、工具反馈、调用用量与会话累计 |
| `interaction_records.py` | 新交互文件与历史 JSONL 的统一读取 |
| `live_interactions.py` | 从交互文件生成实时增量快照，不落盘派生副本 |
| `experiments.py` | 新版事件、结果和附件的离线读取与时间线导出 |
| `records.py` | 读取运行元信息和 JSONL，兼容历史 ICL 日志目录；实时查看允许忽略尚未写完的末行 |
| `status.py` | 打印运行进度和最近记录，不改变实验 |
| `../metrics/summarize.py` | 汇总 ICL 轨迹、调用消耗、IK 拒绝和视频，生成 `summary.json` |
| `../visualization.py` | 为汇总中的每条 ICL 轨迹分别生成多相机视频、关键帧和实测末端轨迹 |
| `../comparison/paired.py` | 汇总既有成对监督实验的 control/treatment 记录 |
| `supervision.py` | 展示监督实验的在线筛查结果、关键帧和视频；未知阈值不补默认值 |

```bash
python -m robouse_rsi analysis status /path/to/batch
python -m robouse_rsi analysis summarize /path/to/batch
python -m robouse_rsi analysis visualize /path/to/batch
python -m robouse_rsi analysis supervision /path/to/supervised-run
```

`status` 和 `summarize` 接受含 `run.json` 的运行目录，或其上一级批次目录。当前读者适配 ICL 日志与原生监督日志，并非任意 benchmark 的统一日志协议；可视化仍要求保存头部、左右腕三个视角，以及 ICL 的双臂末端状态。缺少模型或任务元信息时保留未知，不用历史实验的固定名称替代。关键帧编号表示保存的视频帧索引，不代表实际执行步数或墙钟时间。

`python -m robouse_rsi analysis paired` 分别给出两组在各自已评分回合上的成功率。`paired` 表示同一条记录中两组都有评分的回合数及记录总数。配对成功率只使用这些完整回合，`gains` 和 `losses` 分别统计由失败转为成功和由成功转为失败的回合。

在线监督的输入组织位于 `context/assembly/telemetry.py`，遥测规则位于 `evaluation/detection/telemetry.py`，通用图片拼接位于 `utils/image/montage.py`。`runtime/recording/evidence.py` 组合这些功能，供 `cli/commands/tools.py` 调用，沿用原产物名称。

事后模型复审由 `evaluation/runners/audit.py` 编排，使用 `context/assembly/posthoc.py` 构造输入，经 `orchestration.agents.StructuredAgent`、`runtime.services` 和 `integrations.providers` 调用模型。只有显式指定 `--audit` 才调用模型：

```bash
python -m robouse_rsi analysis supervision /path/to/run --audit
python -m robouse_rsi analysis supervision /path/to/run --audit --reviewer-config /path/to/services.json
```

自定义配置需要支持 `generate` 的 `judge` 角色；未指定时沿用 Codex 默认服务。复审输出独立保存在 `posthoc-judge/output.json`，不覆盖在线判断或 benchmark 分数。

## 统一实验记录

含 `manifest.json` 的新版实验使用 `experiments.py`：按类别与 episode 读取事件、校验并展开附件、输出时间线索引。`status`、`summarize`、`visualize` 同时识别旧 ICL 和新版目录；新版 visualize 生成 `visualization/timeline.json`，链接到已录制的视频；缺少录制帧时，可从事件时间线查看执行过程。见 [实验记录格式](../../runtime/RECORDING.md)。

运行时的四栏界面使用 `python -m robouse_rsi ui runs` 启动，详见 [实时实验界面](../../ui/README.md)。HTTP 服务和页面属于 `ui/`；本目录只提供读取能力，不依赖 UI 或执行层。
