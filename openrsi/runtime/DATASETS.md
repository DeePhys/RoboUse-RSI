# 训练数据

默认把 **实验日志** 与 **训练数据** 分开保存。每次运行的日志留在 `runs/`；结束后，所有实验的训练数据自动汇入 `data/datasets/default/`，也可通过 `recording.dataset_root` 指定其他集合。

```text
runs/<experiment>/<run>/
├── manifest.json                  # dataset_store 指向独立训练集合及来源分片
├── config.yaml / result.json
├── episodes/<episode>/
│   ├── llm/*.json                 # 每次调用的输入、输出、用量
│   ├── benchmark/*.json           # 环境观测、执行动作及结果
│   ├── policy/*.json              # 策略交互
│   └── runtime/*.json             # 调度、工具回执、错误
└── artifacts/                     # 原始日志引用的图片、数组等

data/datasets/default/             # 可独立搬迁，不依赖 runs
├── catalog.json                   # 所有实验、任务结果、样本数和机器人片段索引
├── dataset_info.json              # 所有非空 LLaMA-Factory 数据集的统一注册表
├── README.md                      # 可直接参考的训练数据配置
└── sources/<experiment>--<run>/    # 来源分片；重名时追加顺序号
    ├── source.json                # run_id、原日志位置、结果、代码版本、文件校验值
    ├── training/<episode>/llm/
    │   ├── samples.json           # 标准 ShareGPT 多模态数组
    │   └── index.json             # 行号、来源、用量、结果、排除原因
    ├── images/                    # 训练使用的图片独立副本，分片内去重
    └── robot/<episode>/segment_000/
        ├── data/chunk-000/file-000.parquet
        ├── videos/observation.images.<camera>/chunk-000/file-000.mp4
        └── meta/                  # features、统计、任务、轨迹边界与视频偏移
```

多个实验使用同一个集合，不用逐个进入日志目录寻找训练文件。`catalog.json` 汇总所有来源；`dataset_info.json` 统一注册 VLM 分片，训练时可选择其中一个或多个。机器人片段仍按实际动作接口保存为独立的标准 LeRobot 数据集，索引中保留 `action_schema`、任务和帧数；不会将不同动作定义直接拼成一个训练集。

集合中的图片是经过校验的独立副本，视频和数值数据也实际存放在集合内，不使用指向日志的软链接。删除原日志不会破坏训练数据，搬迁时复制整个集合即可。`source.json` 与 `index.json` 中的原日志位置仅用于追溯，训练不需要它们存在；原事件 ID 和机器人 `source_event_sequences` 保持不变。

`manifest.recording.primary: dual-v1` 表示已生成训练数据并保留 JSON 日志。`manifest.dataset_store.root` 是集合位置，`source` 指定 `sources/` 下的分片；`manifest.datasets` 内的 `llm_file`、`llm_index`、机器人 `path` 相对此分片，而 `samples.json` 中的图片路径相对整个集合。训练数据发布并校验后，日志内的 `training/`、`robot/` 会移除，避免保留两套训练副本。界面仍读取原始交互，不会重复计数。

并发实验的发布由集合锁协调；同一 `run_id` 重复导出不追加重复样本。复制或校验失败时保留本地导出和原日志，重试即可继续，已发布分片不会被覆盖。

## LLM：LLaMA-Factory 多模态格式

训练数据采用 [LLaMA-Factory 官方 ShareGPT 图像格式](https://github.com/hiyouga/LLaMA-Factory/blob/main/data/README.md#multimodal-image-dataset)，不再将 OpenRSI 的内部 `messages + training + metadata` 包装作为默认训练文件。

下面是结构示意；真实导出保留全部输入文本、历史记忆和本轮原始回答，不用示意文本替换它们：

```json
[
  {
    "conversations": [
      {"from": "human", "value": "根据观测生成动作。\n<image>"},
      {"from": "gpt", "value": "{\"actions\": [[0.01, 0.0, 0.0]]}"}
    ],
    "images": ["sources/example--run/images/image-000001.jpg"],
    "system": "输出约束或系统指令",
    "tools": ""
  }
]
```

- `conversations[].value` 是文本，图片位置用 `<image>` 表示，与 `images` 按顺序一一对应；图片路径相对于训练集合根目录。训练副本独立于日志，同一分片内的重复图片引用共用一份文件。
- Codex 导出实际 prompt 与解析前的回答文本；适配器生成的 `act` 包装不作为训练目标。HTTP 对话按消息顺序转换，连续 user 文本合为一轮；工具调用与返回对应 `function_call` / `observation`。
- API 单独传入的输出格式、JSON Schema、工具选择约束转成显式 `system` 指令，原始值保存在 `index.json`。工具定义以 JSON 字符串存入 `tools`。这是训练格式的转换，原始请求仍以交互记录为准。
- 最后一条回答是本次训练目标。使用 `mask_history: true`、`train_on_prompt: false`，避免将历史回答与输入一起作为监督目标。
- token 用量、运行角色（planner / screen / judge）、任务结果和原记录链接放在 `index.json`。失败任务的完整真实交互也可导出，**格式有效不等于成功示范**，需按用途进一步筛选。
- 上下文不完整、只有适配器输出、非标准角色排列或未支持模态的记录不会混入训练数组；索引中 `row: null` 并说明原因。原始 JSON 在默认 `both` 模式下仍保留。

在 LLaMA-Factory 自己的训练 YAML 中加入以下数据设置，再配置实际的模型、template 和训练参数：

```yaml
dataset_dir: /absolute/path/to/data/datasets/default
media_dir: /absolute/path/to/data/datasets/default
dataset: <dataset_info.json 中的一个或多个名称，以逗号分隔>
mask_history: true
train_on_prompt: false
```

`dataset_info.json` 已生成字段映射，不用手工注册；多条 episode 分别注册。无有效样本的 episode 保留空数组和索引，但不注册成可训练数据集。多个实验的名称均在同一注册表内；搬迁时保留整个训练集合，并更新上述两个路径。

集合中的 `training` 保存标准训练格式；日志中的 `episodes` 面向查看与诊断。可选 `primary: training` 模式下，`episodes/llm/round-*.json` 仍是供界面使用的精简内部记录，不是 LLaMA-Factory 的数据入口。

## 原始日志与可复用样本的边界

默认 `both` 模式完整保留原交互记录中的 IK 拒绝、框架恢复与保持步骤，训练数据则单独筛选：

| 情况 | 原始 JSON 日志 | LLM 训练对话 | Robot 训练帧 |
| --- | --- | --- | --- |
| LLM 返回动作，但被 IK 拒绝、未执行 | 保留模型调用和拒绝原因 | 保留真实请求与回答 | 不生成帧 |
| 框架自动生成保持动作，没有调用模型 | 保留来源、命令和结果 | 不新增对话 | 排除已确认的框架保持步骤 |
| 拒绝或恢复反馈确实进入下一轮模型输入 | 保留 | 按实际提交内容保留 | 反馈本身不生成帧 |
| 模型/策略要求等待或保持抓取，并实际执行 | 保留 | 有实际模型调用则保留 | 保留，不按位移大小过滤 |

只有适配器本地输出、没有真实请求/响应证据的 `generate` 调用不生成训练对话。原生 SDK 的 `next` 仅保存可观测边界，索引标明上下文不完整并排除出训练数组。

Robot 的过滤依据是显式 `action_source: harness_safety_hold`，或能够对应同一个控制步骤的框架下发与完成回执。`executed: false` 的转换记录也被排除。`manifest.datasets.<episode>.robot_selection` 保存候选数量、保留数量、排除原因和来源事件序号。筛选不改写原始日志，也不更改模型当时真实收到的输入。

例如，原实验执行了“1 步框架保持 + 10 步模型末端控制”，训练集只保留后 10 步，原始控制步号仍为 1–10。同一轨迹中间若排除了一个已执行步骤，两侧分为不同 segment，避免训练读取时误认为状态连续；每个样本的执行前后观测仍来自原控制步，不跨越缺口拼接。

## Robot：逐控制步采集

筛选后的每一帧对齐 `observation_t → action_t → observation_{t+1}`。保存的是环境实际接受并执行的命令，不是 VLA 尚未执行的预测动作块，也不是 LLM 提出的但被 IK 拒绝的动作。执行命令和传感器测得的下一步状态分别保存；执行成功并不意味着精确到达目标。

| Feature | 含义 |
| --- | --- |
| `observation.state` | 动作执行前的机器人状态；维度名称在 `meta/info.json` |
| `observation.images.<camera>` | 同一控制步的各相机 RGB 图像 |
| `action` | 下发给环境控制接口的动作向量 |
| `next.observation.state` | 执行后的实测状态 |
| `timestamp` | 本片段的控制时间 `frame_index / fps`，不含 LLM 等待时间 |
| `openrsi.control_step` | 原实验控制步号；历史单步服务记录使用已确认执行序列索引 |
| `episode_index / frame_index / index / task_index` | LeRobot 的轨迹、帧和任务索引 |

动作字段顺序、形状由实际接口确定。关节命令与末端位姿命令不会填零混成同一种动作：发生表示切换时生成独立 segment，保留所属轨迹与控制步偏移。`manifest.datasets` 保存动作接口说明；不会把测得的关节位置冒充 IK 后实际下发的关节目标。

当前使用[官方 LeRobot v3](https://huggingface.co/docs/lerobot/lerobot-dataset-v3) 写入器，**每个相机保存 MP4，动作与状态保存 Parquet**：

- `data/chunk-000/file-000.parquet`：一行对应一次实际控制，包含上表的数值字段；不再内嵌相机图片。
- `videos/observation.images.<camera>/chunk-000/file-000.mp4`：该相机每次动作执行前的 RGB 观测，采用 H.264 / YUV420P / CRF 18；帧数与控制行数一致。该编码有损，默认 `both` 模式仍在原始附件中保留采集图片。
- `meta/info.json`：`codebase_version: v3.0`、FPS、动作维度名称、相机 `dtype: video`、分片路径模板。
- `meta/episodes/chunk-000/file-000.parquet`：轨迹的行号范围、数据分片、各相机视频分片及起止时间；视频位置是 `from_timestamp + timestamp`，不能只凭文件名或原实验步号定位。
- `meta/stats.json`、`meta/tasks.parquet`：归一化统计和任务文本索引。

例如 200 次控制、25 Hz、3 个相机，会生成 200 行动作/状态，以及 3 段各 200 帧、8 秒的视频。第 10 行（零起始）对应片段时间 0.4 秒的执行前图像及本次动作，不额外添加末尾观测帧，也不把等待 LLM 的时间算进训练视频。原实验的演示视频可以包含额外画面，不用它替代训练相机流。

写入完成后校验所有动作值、各相机视频的帧数和时间戳，并用官方 `LeRobotDataset` 抽取首、中、末帧读回。没有相机观测的环境只导出数值数据，不生成空视频。编码失败时保留原记录，不静默降级为图片内嵌模式；临时 PNG 在视频写完后由官方写入器清理，空目录也会移除。LLM 的图像可能经过裁剪、拼接或压缩，因此仍保存其实际输入版本。

```python
from lerobot.datasets.lerobot_dataset import LeRobotDataset

path = "data/datasets/default/sources/<source>/robot/episode_000/segment_000"
dataset = LeRobotDataset("openrsi/example", root=path, video_backend="pyav")
frame = dataset[0]
print(frame["observation.state"], frame["action"])
print(frame["observation.images.cam_head"].shape)  # 实际相机名见 meta/info.json
```

通用 benchmark codec 在每个动作块内部逐步采集；RoboDojo ICL 的单步服务记录和窗口监督路径也已接入。自定义环境需要提供完整状态、图像、明确的控制频率及动作语义。缺失控制频率、动作间观测或不支持的数据类型时，整理失败并保留原记录，不自动补帧或猜测 FPS。机器人数据集的正常读写不代表该 benchmark 的仿真兼容性或任务成功率已重新验证。

## 配置与恢复

默认相当于：

```yaml
recording:
  mode: standard
  primary: both
  dataset_root: data/datasets/default
```

路径相对于启动命令的工作目录，保存到 manifest 时转为绝对路径。不设置 `dataset_root` 时使用项目 `data/datasets/default`；环境变量 `OPENRSI_DATASET_ROOT` 可指定默认集合，显式配置优先。

`primary` 支持 `both`（默认，两种都保存）、`interactions`（仅 JSON 交互及附件）、`training`（仅训练数据与精简诊断，校验后移除原交互）。也可用 `OPENRSI_RECORDING_PRIMARY` 覆盖。`debug` 模式保留完整调试记录，不自动生成训练数据。只有正常结束（`completed` 或 `budget_exhausted`）且包含有效图文样本或实际控制帧的实验才导出。启动失败、运行错误、中断和空实验仅保留日志；跳过原因记录在 `manifest.recording.training_export`。正常运行但任务得分为 0、`task.success=false` 的轨迹仍可导出，任务成功与否不作为运行有效性的判断。

LeRobot 的依赖与仿真环境分开安装：

```bash
uv venv .venvs/datasets --python 3.12
uv pip install --python .venvs/datasets/bin/python -r environment/datasets-requirements.in
export OPENRSI_DATASET_PYTHON="$PWD/.venvs/datasets/bin/python"
```

默认先使用项目 `.venvs/datasets/bin/python`，没有该环境时使用当前解释器；也可通过上述环境变量指定。写入器通过独立进程运行，不要求每个 Isaac Sim / RoboCasa 环境安装 LeRobot。

如果依赖或字段问题导致整理失败，错误保存在 `manifest.recording.finalization_error`，原记录保留。解决后可以重试；也可对历史 `interactions-v1` 运行显式执行：

```bash
python -m openrsi datasets finalize runs/<experiment>/<run>
# 首次导出到指定集合：
python -m openrsi datasets finalize runs/<experiment>/<run> --output data/datasets/my-study
```

命令只处理已结束的实验，自动和手动导出使用相同筛选规则：运行失败或中断返回 `skipped`，不会创建数据分片。正常结束的多 episode 实验也会排除运行失败及没有有效样本的 episode，保留其原日志。其余数据在暂存目录中完成官方读回验证后发布结果，遵循 manifest 中记录的目标格式；没有目标设置的历史交互记录默认保留 JSON 并生成训练数据。失败时原文件不变。已完成整理的实验不可继续追加事件，应启动新的实验。

再次运行 `datasets finalize` 会升级尚未转换的旧数据：VLM 对话导出 ShareGPT；旧 LeRobot 内嵌图片转换为视频，并逐项核对所有数值列完全一致。原交互、附件、片段路径和事件关联保留。已为当前格式时命令幂等。`training-v1` 的图片转换直接读取旧 Parquet，不依赖已删除的原始交互，也不会还原这些交互。

现有日志中的旧训练导出也可用此命令集中发布。已发布的集合不因再次传入不同 `--output` 自动复制或移动；需要搬迁时整体复制集合，并更新日志 `manifest.dataset_store.root` 供界面定位。独立训练只需要新集合路径，无需保留或修改日志。

## 用训练集合微调

[LLaMA-Factory + Qwen3-VL-2B LoRA 试跑](../../docs/qwen3-vl-lora-smoke.md)提供独立环境、配置、完整上下文预检和 adapter 重新加载的命令。训练直接使用集合的 `dataset_info.json` 和图片，不需要读取原日志。
