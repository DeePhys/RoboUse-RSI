# 实验记录格式

每次调用只保存一个格式化 JSON 文件。开始时写入输入，结束时在同一文件补全输出、用量和状态。界面、分析与回放读取这一份记录，不再自动生成 JSONL、`*.formatted.json` 和 `dialogues/` 三套副本。

事件契约仍是 `schema_version: "1.0"`；`manifest.json` 中的 `recording.storage: interactions-v1` 标明新的存储布局。按交互对象分为 LLM、Policy、Benchmark 和 Runtime，功能角色独立保存在 `role` 中。

```text
runs/<run_id>/
├── manifest.json                 # 版本、代码来源、保存模式与 episode 列表
├── config.yaml                   # 实际配置，凭据脱敏
├── result.json                   # 整体运行状态、评分与统计
├── episodes/<episode_id>/
│   ├── result.json               # 本次尝试的结果
│   ├── llm/call-<key>.json        # 一次模型交互的输入、输出及用量
│   ├── policy/call-<key>.json     # 一次策略调用的观测与动作
│   ├── benchmark/call-<key>.json  # 一次环境调用及返回
│   └── runtime/event-<seq>.json   # 未归属调用的运行事件
├── artifacts/
│   ├── images/                   # 图像，按内容摘要去重
│   ├── arrays/                   # 无损 NPY 数组
│   ├── binary/                   # 其他二进制内容
│   └── code/                     # 源码和差异快照
├── products/                     # 可发布经验、Skill、配方和训练数据
├── media/                        # 视频及帧到控制步的对应关系
└── debug/                        # 仅 debug 模式保留原始 SDK / 进程文件
```

四个类别均采用相同规则：有 `operation_id` 的事件合并到该类别下的同一调用文件；没有操作标识的事件单独保存为 `event-<seq>.json`。文件名中的 key 用于稳定定位，先后顺序以记录中的 `sequence` 为准。同一个操作的开始、公开请求、响应、完成等事件不会各存一份完整输入输出。

## 查看一次交互

直接打开 `episodes/<episode_id>/llm/call-*.json`。主要内容在文件顶部，关联与审计信息放在末尾的 `events` 中。

| 字段 | 内容 |
| --- | --- |
| `category / operation / role / status` | 交互对象、调用方法、功能角色和状态 |
| `input` | 本轮输入：`instructions` 是指令，`messages` 是完整有序消息列表；若未报告公开请求，则保存调用输入 |
| `adapter_input` | 仅当适配器输入与公开请求不同才另存 |
| `output` | 本轮输出；接口返回多条文字或工具调用时放在 `items` 中 |
| `usage` | 接口报告的用量；未提供时不虚构计数 |
| `model / duration_ms / error_type` | 有观测值时保存模型、耗时和错误类型 |
| `events` | 原始事件的顺序、时间、关联标识及字段绑定 |

文本和 JSON 对象直接内联，不截断，不必跳转到哈希命名的文本附件。协议本来是 JSON 字符串时仍保留字符串，包括空白和类型；不同时保存解析后的副本。界面可以在内存中展开其内容。图像和数组等二进制数据保留相对实验根目录的附件引用，移动整个目录后仍可读取。

相同的调用输入与公开请求、相同的模型响应与返回值，只在文件中存一次；`events[].bindings` 指向同一文件的顶层字段，由统一读取器恢复原事件。这些绑定不需要打开另一个文件。 模型接口原本名为 `input` / `output` 的消息字段在阅读面改名为 `messages` / `items`，避免 `input.input` 和 `output.output`；末尾 `field_aliases` 保存可逆的字段映射，读取器还原原协议，不复制内容，也不改写消息正文或工具参数。不同轮次实际提交的完整上下文仍分别保留，保证每轮文件可独立阅读；图片和数组则跨轮按内容摘要去重。

工具执行记录按自身类别保存一次。界面读取时通过调用 ID 将实际回执关联回模型对话，不为展示再复制一份工具日志。原生 SDK 的累计 token 用量保留在其通知事件中，不能当成每次 `next` 的消耗；SDK 内部不可观察的完整上下文不会被伪造。

## 写入、读取与历史兼容

文件采用 UTF-8、两空格缩进和末尾换行。写入在跨进程锁内执行，通过同目录临时文件原子替换；失败时保留之前完整的文件，临时文件不参与读取。序号分配也原子更新。读取实时快照时使用共享锁，避免并发更新导致游标跳过事件；游标只返回新增事件，不重复统计已读调用。

调用完成只更新自己的文件；无关调用不重写。实验结束时，尚未返回的调用标记为 `interrupted` 或 `incomplete`，不会假装得到输出。隐藏的 `.recording.lock`、`.recording-sequence` 是内部同步状态，不是额外一套实验数据。

历史 JSONL 和附件仍兼容读取，不自动修改既有实验。显式附加到历史运行时沿用其 JSONL 布局，但也不再自动生成阅读副本。旧的 formatted / dialogue 副本导出模块已移除；已有文件不受影响，程序读取历史 JSONL 或新的交互文件。

旧附件需要分类整理时，可运行：

```bash
python -m openrsi organize-artifacts runs/<run_id>
```

这是历史附件整理工具，不是新格式转换命令。它验证后替换已结束的实验目录，并在同级 `.artifact-backups/` 保留原目录；运行中的实验拒绝迁移。

## 使用

Agent 配置以及探索的外层配置可指定：

```yaml
recording:
  mode: standard
```

- `standard`：保存公开接口的输入输出、实际执行证据和必要附件。临时推理文件位于系统临时目录，结束后清理。
- `replay`：额外保留适配器提供的完整 `execution_trace`，包括逐控制步传感器数据。不会凭空获得仿真器不支持的状态检查点。
- `debug`：保留完整执行轨迹和原始 SDK / 服务工作目录。

ICL 与专项评测入口可使用 `OPENRSI_RECORDING_MODE=standard|replay|debug`。原始 benchmark 自己产生的原生结果或视频可能位于其所属目录，不能把这些文件误当成统一结果。Benchmark 验证/资源准备的诊断报告不属于任务评测结果。

当前接入：通用 Agent、RoboDojo Agent 宿主、探索外循环、原生窗口监督、ICL 启动与日志、直接策略评测 CLI，以及 RoboCasa / tracked / targeted / branching 的专项评测 CLI。独立 Python `EpisodeRunner` 可注入 `recorder`；纯算法评测函数仍允许不启用记录器。旧成对 shell 实验驱动的批次管理与原生第三方文件仍保留其工具协议。

## 事件与关联

四类日志共享 `core.recording.ExperimentEvent`：

| 字段 | 意义 |
| --- | --- |
| `schema_version / run_id / episode_id` | 格式版本、运行与一次尝试 |
| `event_id / sequence / timestamp` | 唯一事件、全局写入顺序、UTC 时间 |
| `category / event / role` | 交互对象、事件类型、功能角色 |
| `operation_id / parent_operation_id` | 同一次操作的开始/完成/失败，以及上级操作 |
| `links` | 扩展关联，如观测和记忆选择引用 |
| `data` | 各事件特有字段 |

`call.started` 在调用前落盘，`call.completed` 或 `call.failed` 在返回后落盘。统一事件 API 仍使用 `input_ref / output_ref` 字段名；新记录返回内联值，图片等二进制内容才使用附件引用。服务调用还保存服务名、模型配置、会话与调用参数。流式 SDK 的模型内部上下文不可见，记录中标明可见性；不把适配器输入冒充内部完整提示。

通过 `request.submitted` 保存 Chat HTTP、Structured Chat 和 Codex CLI 实际公开提交的输入。原生工具会话保存初始输入、逐次工具反馈和 SDK 公开的完成事件。ICL 保留其完整有序请求和实际动作回执，图片去重、文本完整内联；gap 不会删除底层的执行证据。

`sequence` 是日志写入顺序，不是仿真步号。异步筛查结果保留被审查窗口，返回时间不能代替观测时间。`next` 等 SDK 服务调用次数也不等于服务内部推理轮数；用量仅统计可观察的数据，不把未知费用记为零。

## 结果

结果统一包含：

- `execution`：运行状态与原因，例如 `completed / error / interrupted / budget_exhausted`。
- `task`：原生任务判定、来源和详情。没有评分时 `success: null`。`score` 保留显式分数，或从规范 `EpisodeResult.metrics.episode_score` 映射，不根据成功标志伪造分数。
- `metrics`：可观察的调用次数、失败调用数、控制步数、用量，以及方法专属指标。

Agent 自己宣称完成不能代替 benchmark 评分。整个实验的 `task.success` 是 `any_success` 聚合；评测比较应同时使用 `scored_episodes / successful_episodes`，不能把多次尝试中成功一次当作单次成功率。

经验发布需要的 audit / recipe 文件保存在 `products/<episode_id>/`。配方附带可独立发布的数组附件；这是可移植产物，不是每轮重复的 memory 快照。

## 查看与扩展

```bash
python -m openrsi ui runs/<run_id>
python -m openrsi analysis status runs/<run_id>
python -m openrsi analysis summarize runs/<run_id>
python -m openrsi analysis visualize runs/<run_id>
```

`ui` 启动[实时实验界面](../ui/README.md)，自动增量读取四类日志，支持角色筛选、输入输出展开、图片和已保存视频查看。它直接读取原始记录，无需先运行 `visualize`。

新版 `visualize` 用于离线导出 `visualization/timeline.json`，包含事件索引、结果和视频路径。旧 ICL 目录仍使用原来的视频与轨迹可视化。

```python
from openrsi.analysis.experiments import events, resolve_artifact

rows = events("runs/<run_id>", category="llm")
request = next(row for row in rows if row["event"] == "call.started")
original_input = resolve_artifact("runs/<run_id>", request["data"]["input_ref"])
```

不提供 `execution_trace` 的通用 Agent 环境，会从已保存的规范观测生成多相机视频，并在 `media/<episode_id>/frames.json` 保留帧到控制步、来源事件的对应关系。观测缺步时保留实际步号，不插值补帧；播放帧率不是实验墙钟速度。视频编码依赖 `imageio-ffmpeg`，包含在 runtime 安装项中。

读取器检查附件路径和摘要。`events(..., resolve=True)` 可展开附件，但大图像/数组会占用内存；界面应按需加载。

事件与文件契约在 `core/recording.py` 和 `core/recording_format.py`；写入在 `runtime/recording.py` / `recording_interactions.py`；统一读取在 `analysis/interaction_records.py`，离线分析与实时界面均复用它。历史附件整理在 `runtime/recording_migration.py`。接入层用 `core.recording.record_evidence()` 报告公开请求和响应，不直接创建实验目录。新增算法继续通过运行层记录，不需要各自再设计日志格式。
