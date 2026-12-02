# RoboCasa / RoboTwin 监督运行

本页介绍 `robouse-rsi supervise` 的 RoboCasa / RoboTwin 实验入口。**RoboDojo 使用另一条原生 Python 路径**，启动配置和模型输入输出见 [RoboDojo 监督运行](NATIVE.md)。两个入口的参数、判定枚举和预算分别定义。

Spotter 六组实验现有显式 `--preset`，原始参数、RoboDojo 适配配置和示范要求见 [六组实验配置](EXPERIMENTS.md)。


这条流程由冻结的 VLA/WAM 策略推进任务。监控模型筛查已经执行的窗口，判定模型只处理需要关注的窗口；确认需要介入后，运行时暂停策略、执行有预算的动作计划，再交还策略并检查修复是否生效。

实现参考 Spotter 官方库 `zqc3117/Spotter`，对照版本为 `e90090cbbd625d27f140b771cf72dfe0110b4a9d`。运行只调用 RoboUse-RSI 自有代码以及第三方模型/benchmark，不导入或执行 Spotter 仓库。已有功能按职责复用，不另设论文专用环境。

## 与可替换 Methods 的关系

本页的 RoboCasa/RoboTwin 成对实验由现有 shell driver 编排，不使用 `orchestration/workflows/window_supervision.py`，不能直接传入它的 `screen_every` 等配置。RoboDojo 原生 Python 窗口监督使用 `WindowSupervisionWorkflow`，以 `pending`、风险门控和 `verification_due` 组织筛查与验证，执行能力由 Runtime 提供。

通用 `EpisodeWorkflow` 另有动作执行前后检查流程，`AgentWorkflow` 则组织工具决策循环。它们当前不是可任意互换的监督入口。四种流程及适用接口见 [Methods 指南](../../methods/README.md)。

## 使用

从项目根目录运行，先检查本地资源：

```bash
.venv/bin/python -m robouse_rsi supervise pi05 OpenSingleDoor:0:0 --preflight
.venv/bin/python -m robouse_rsi supervise robotwin handover_block:0:0 --dry-run
```

模型服务就绪后运行一条任务：

```bash
# POLICY_URL 指向已启动的策略服务；QWEN_PORTS 指向本地模型服务。
export POLICY_URL=http://127.0.0.1:8900
export QWEN_PORTS=8301
.venv/bin/python -m robouse_rsi supervise pi05 OpenSingleDoor:0:0 \
  --engine qwen --execution bounded --max-ahead 1 --window-chunks 1 \
  --arm treat --max-interventions 8 --action-budget 8 --experiment-name door-supervised
```

`pi05`、`cosmos` 对应 RoboCasa；`robotwin` 对应 RoboTwin。RoboDojo 监督使用 `serve robodojo --rollout supervised`；本页的 `supervise` 宿主不接收 RoboDojo family，不能直接混用。

服务启动沿用 `robouse-rsi policy <family>`、`robouse-rsi judge` 或自备已兼容的服务。模型路径、Python 环境、API 凭据仍配置在原服务层或本机 `environment/env.sh` 中；新入口不安装模型、不下载权重，也不在预检时请求模型。`--preflight` 仅验证本地资源，服务在线和真实仿真需实际运行验证。

## 监督记录

RoboDojo 的实验配置快照包含 `supervision_backend: window_supervision`。RoboCasa 和 RoboTwin 将 `supervision_backend: paired_supervision` 写入每条 `results.jsonl` 结果。`ctrl_only` 标识仅运行对照组的回合。

## 运行步骤及归属

| 步骤 | RoboUse-RSI 实现 |
| --- | --- |
| 创建回合、同场景 control/treatment、队列与 lane | `runtime/launch/supervision_lane.sh`、`runtime/launch/supervision.py` |
| 模型加载与策略推理 | `integrations/models/`、`integrations/models/servers/`、`integrations/transport/inference/` |
| 环境生命周期、动作与观测 | `runtime/hosts/` 组合 `integrations/benchmarks/` |
| 历史相机帧、动作遥测和 montage | `context/assembly/telemetry.py`、`utils/image/montage.py`、`cli/commands/tools.py` |
| 风险评分、遥测规则与模型异常处理 | `evaluation/detection/screener.py`；`evaluation/runners/screening.py` 负责文件 I/O 和 GPU lease |
| VLM 判定、计划与上下文续接 | `integrations/providers/`、`config/prompts/`，由 driver 编排 |
| 动作能力与参数验证 | `execution.tools.ModelAPI`；原生执行在 `integrations/benchmarks/control/` |
| 经验检索、示范、修复记录 | `context/selection/`；用户数据在 `data/memory/` |
| 示例构建、待审经验草稿 | `context/memory/ingestion/`、`context/memory/storage/` |

模型只拿相机图像、关节/末端/夹爪状态、已执行动作与反馈。任务成功信号和物体真值由 harness 用于结束回合与统计，不注入模型提示。

### 筛查、接管与验证

筛查默认使用 Qwen。设 `SCREENER_ENGINE=codex SCREENER_MODEL=gpt-6-astra SCREENER_EFFORT=medium` 可改为本机已登录的 Astra；判定模型由 `--engine` 单独选择。此替换沿用原筛查提示、风险解析、遥测规则和阈值，属于模型替换实验。Codex 不提供 Qwen 的 `max_tokens`、`temperature` 控制；每次筛查的实际模型、参数和调用证据保存在 `screen_w<N>.json` 及 `screen_w<N>_codex/` 中。`--no-screen` 跳过筛查，不调用上述模型。

可设置连接异常参数，例如 `SCREENER_TIMEOUT=180` 秒、`QUOTA_TRIES=1`、`QUOTA_WAIT=30` 秒，分别控制筛查超时和配额重试；`CODEX_FALLBACK_AFTER=0` 关闭独立 API 回退。这些参数控制异常处理，不是轨迹步数或干预预算。

- 普通窗口先筛查。默认连续两次报警才进入判定；新的空抓规则命中可立即复核。网络错误、解析错误直接请求复核，不能充当正常结果。
- 判定返回 `ok`、`intervene` 或 `giveup`。只有 `intervene` 且预算允许才打开动作窗口。无效判定保存原始响应并使 lane 报错，不能默认为 `ok`。
- `execute_plan` 分段执行，保留 checkpoint、空抓、伺服偏差、接触力与预算终止条件；返回执行记录与新图像供模型决定继续或交还策略。
- 修复后的验证窗口绕过普通筛查门控；只允许观察和报告，不允许立即重复修复。下一次需要介入时重新走正常判定。
- 默认不允许仿真 rewind。`--action-budget` 限制一次介入的动作数，`--plan-rounds` 限制计划段数；`--window-chunks` 是每窗口的策略 chunk 数，不是每个 chunk 的底层动作步数。

### 异步方式

`--execution bounded` 对应有界异步监督：策略可在模型检查时继续，所有待检窗口合并展示；`--max-ahead` 默认为 1，最多为 2，与 montage 最多三窗一致。只有确认接管时才等待当前动作窗口结束，再从当前状态修复。任务在后台结束后取消本回合尚未完成的检查。

异步支持无 shell 工具的 `qwen` 和 `api` 判定通道。CLI agent 使用 `--execution sync`；不再悄悄切换执行方式。`--no-screen` 可关闭第一层筛查，`--arm ctrl` 仅运行策略基线，`--arm both` 在相同任务/seed/episode 上执行两组。

## 记忆与产物

默认经验库在 `data/memory/{robocasa,robotwin_noreset}/`，初始为空，不随源码发布历史条目。默认 `--learn` 关闭；打开后只写入 `inbox` 草稿，已有经验不会自动改写。图像示范统一存放 `data/fewshot_bank/<family>/<task>/<example>/`，可通过 `FEWSHOT_BANK` 指定外部位置；`--one-shot` 需要已有且有效的示范。外部图像示范需要自行准备，不随源码分发。

`runs/<experiment-name>/<时间-seed>/` 保存 results.jsonl、逐窗口帧和遥测、筛查结果、判定输入与输出、动作计划及执行日志；`_truth/` 单独保存评估真值。异步运行额外保存窗口推进、等待与接管时序。

多条件统计使用 `python -m robouse_rsi analysis supervision-compare --manifest comparison.json`，清单为 `{"runs": ["run-a", "run-b"]}`。逐轮交互、图片和动作统一通过 `python -m robouse_rsi ui runs` 查看，详见 [实验条件](EXPERIMENTS.md)。

## 验证范围

`tests/test_supervision.py` 通过本地 HTTP 测试端点运行真实 driver。此处仍使用成对实验 shell 驱动，不接受 `methods` 的 `window_supervision` 配置；后者用于 RoboDojo 原生 Python 窗口监督。

这些测试覆盖正常放行、连续报警、接管修复、验证时阻止重复动作、无效判定报错、异步超前边界和模型输入的真值隔离。HTTP 测试端点是确定性替身；它们验证程序行为，不能证明真实模型质量或论文成功率。真实实验应另外保留模型来源、环境、预算与原生评分，见 [实验比较](EXPERIMENTS.md)。
