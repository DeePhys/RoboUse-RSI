# Spotter 六组实验

配置对照本地原 Spotter 的 `README_zh.md`「复现论文结果」和「配置参考」，版本见 `licenses/Spotter-NOTICE.txt`。代码仍按 OpenRSI 原有 config、memory、context、methods、runtime、integrations 分工；运行不依赖原 Spotter 目录。

## RoboCasa / RoboTwin

现有 `supervise` 入口新增六个显式预设：

| 表中条件 | `--preset` | 差异 |
| --- | --- | --- |
| Qwen short context | `qwen-short` | TEL=3、KEEP=3、COMPACT=22000、最多3次干预、一次风险确认；π0.5窗口2块 |
| Qwen full context | `qwen-full` | 原版本各策略的完整上下文设置 |
| Qwen 1-shot | `qwen-one-shot` | full context + 1个已审批示范 |
| GPT with screener | `gpt-screen` | 本地 Qwen 筛查，GPT Responses 判定 |
| GPT no screener | `gpt-no-screen` | 每个可判定窗口直接请求 GPT |
| GPT 1-shot | `gpt-one-shot` | GPT + Qwen筛查 + 1个已审批示范 |

例如，先检查本地资源，再在服务就绪后运行：

```bash
python -m openrsi supervise pi05 OpenSingleDoor:500:0 --preset qwen-short --preflight
python -m openrsi supervise pi05 OpenSingleDoor:500:0 --preset qwen-short --arm treat
```

`pi05` 和 `cosmos` 对应 RoboCasa，`robotwin` 对应 RoboTwin。原六行表来自 RoboCasa；迁移到 RoboTwin 使用其单独的默认值，不代表复现 RoboCasa 表格。

所有预设固定同步监督、禁止 rewind、步数倍率1.8、关闭学习；Qwen 修复思考设为0。full context 的 KEEP/COMPACT 为 RoboCasa 20/110000、RoboTwin 10/40000；TEL 为 Cosmos 40、π0.5 10、RoboTwin 10。short context 同时改变上下文、确认和干预预算，不能仅改历史长度就称为原条件。

预设拒绝冲突的显式 CLI 参数和算法环境变量，且检查 `config/env.sh` 是否覆盖了这些值。机器路径、服务地址、凭据和示范库路径仍由现有服务配置负责。自定义实验可不传 `--preset`，保留原入口的行为。未指定 run 名时，各预设使用不同名称；重复运行仍应指定新的 `--run`。

GPT 预设走原 `api` 通道，凭据由 `OPENAI_RESPONSES_URL` / `OPENAI_API_TOKEN_FILE` 等现有 provider 设置提供。使用本机 Codex 可以做自定义 `--engine codex --model gpt-6-astra --execution sync` 实验，但它的调用协议与 API 预设不同。

### 本机三组 GPT 单轨迹实验（2026-11-03）

本批按用户确认使用 RoboCasa / π0.5，三组均为 `PnPCabToCounter:500:0`，每组只执行一条 treatment 轨迹。每条共用原任务的 500 × 1.8 = **900 步上限**，策略动作和修复动作共同计入；成功或原有终止条件可以提前结束。同步监督、窗口1块、连续2次风险确认、最多8次介入、每次8个动作、最多5段计划，禁止 rewind、关闭学习。

| 本批条件 | 判定 | 筛查 | 示范 |
| --- | --- | --- | --- |
| GPT no screener | 本机 Codex 的 GPT-6 Astra | 关闭；原任务门控仍保留 | 无 |
| GPT with screener | 本机 Codex 的 GPT-6 Astra | GPT-6 Astra | 无 |
| GPT 1-shot | 本机 Codex 的 GPT-6 Astra | GPT-6 Astra | 官方 Spotter v1.0 的1个已审批示范 |

这是用户授权的自定义模型替换：启用筛查时以 Astra 替换原 Qwen，GPT 判定使用本机 Codex 登录而非独立 Responses API。筛查仍使用原提示、风险解析和阈值；Codex 通道不提供原 Qwen 的 `max_tokens`、`temperature` 参数，不能将这些调用参数视为相同。原来的六个 `--preset` 保持不变，本批用显式自定义配置运行，不修改预设以接受模型替换。

本机尚未部署 Qwen3.8-27B-FP8，三组 Qwen 按用户要求暂缓。本批三组 GPT 已各完成一条正式轨迹，并通过真实终局、调用记录、上下文用量及示范附件审计：均执行900步，任务未成功；no-screener / with-screener / 1-shot 分别发生20 / 35 / 33次模型调用。模型和通道有替换，这不是论文成功率复现。汇总见 [summary.json](../../../runs/spotter-six-20261103/summary.json)，完整证据见 [audit.json](../../../runs/spotter-six-20261103/audit.json) 及各组 `results.jsonl`。调试中的无效试跑单独保留，不计入正式结果；1-shot 的墙钟时间包含连接恢复期间的暂停，不用于速度比较。各组 `resolved-config.json` 保存实际命令与环境参数，1-shot 示范来自训练 seed 195，与本批评估 seed 500 分开。

连接异常策略单独记录：`SCREENER_TIMEOUT=180` 为每次筛查的超时秒数；`QUOTA_TRIES=1`、`QUOTA_WAIT=30` 为 driver 的配额重试次数和等待秒数。这些设置不改变环境步数、风险阈值或修复预算。`CODEX_FALLBACK_AFTER=0` 禁止失败后自动改用独立 API。

### 可视化与实验清单

`analysis supervision-compare` 读取已有轨迹、模型输入输出与执行记录，不启动模型或仿真。manifest 的 `conditions` 每项包含唯一 `name`、`directory`、`status`，并用 `task` / `seed` / `episode` 指定要展示的一条轨迹；`directory` 相对于 manifest 所在目录解析。等待服务和运行中的条件仍可展示，但不能记为任务失败或成功。

从项目根目录生成页面，并用只监听本机的 HTTP 服务查看；下面以空闲端口8767为例：

```bash
python3 -m openrsi analysis supervision-compare \
  --manifest runs/spotter-six-20261103/manifest.json \
  --output runs/spotter-six-20261103/index.html
python3 -m http.server 8767 --bind 127.0.0.1 --directory runs
```

浏览器打开 `http://127.0.0.1:8767/spotter-six-20261103/`；远程 IDE 需转发该端口。页面使用相对路径读取帧和录像，因此文件服务应覆盖 `runs/`，不只覆盖 `index.html` 所在文件夹。页面是已保存证据的快照；本批 runner 定期重生成，浏览器刷新后查看最新状态。实现位于 `openrsi/analysis/supervision_compare.py`。

## RoboDojo 原生适配

原生入口继续使用 `serve robodojo --rollout supervised --reviewer-config FILE`。六个配置文件位于 `openrsi/config/experiments/`：

| 条件 | reviewer 配置 |
| --- | --- |
| Qwen short | [spotter_robodojo_qwen_short.yaml](../../config/experiments/spotter_robodojo_qwen_short.yaml) |
| Qwen full | [spotter_robodojo_qwen_full.yaml](../../config/experiments/spotter_robodojo_qwen_full.yaml) |
| Qwen 1-shot | [spotter_robodojo_qwen_one_shot.yaml](../../config/experiments/spotter_robodojo_qwen_one_shot.yaml) |
| GPT with screener | [spotter_robodojo_gpt_screen.yaml](../../config/experiments/spotter_robodojo_gpt_screen.yaml) |
| GPT no screener | [spotter_robodojo_gpt_no_screen.yaml](../../config/experiments/spotter_robodojo_gpt_no_screen.yaml) |
| GPT 1-shot | [spotter_robodojo_gpt_one_shot.yaml](../../config/experiments/spotter_robodojo_gpt_one_shot.yaml) |

启动 Pi0.5 与仿真的完整步骤见 [NATIVE.md](NATIVE.md)，将其中 `--reviewer-config` 替换为所选文件，并使用新的结果目录。模型 endpoint、model ID、策略 checkpoint 仍需匹配实际部署。

GPT 示例使用 `structured_responses`；若沿用本机 Codex 登录，将 `gpt` 服务改成：

```yaml
gpt:
  adapter: codex_structured
  settings:
    model: gpt-6-astra
```

同时从 judge profile 移除 `max_output_tokens`，保留 `effort`。with-screener 的 screen 仍绑定本地 Qwen；要用 Astra 筛查可另行改绑定，但那是不同的实验条件。

原生配置的行为：

- `supervision.bounded: false` 使用同步监督。`window_chunks`、`confirm_windows`、`max_interventions` 控制窗口、确认与干预预算；配置中的 `window_chunks` 优先于 CLI 默认值。
- `supervision.history.telemetry_chunks` 选择近期执行交互，0为全部；`keep_recent_turns` 选择保留图片的近期已完成 judge 轮数，0关闭 judge 历史。启用后还保留首轮图片，较旧轮仅留截短文本；不会丢弃实际存储的记忆。
- judge 决策以零动作 annotation 写入现有 `InteractionMemory`，不增加执行步数。运行时从记忆选择证据，context 只渲染，provider 只传输。
- `screening: false, judge_without_screen: true` 跳过 screen，逐窗进入 judge；修复后仍验证。仅设置 `screening: false` 保留关闭监督的旧语义。
- `supervision.one_shot: true` 注入一个示范，`fewshot_bank` 相对于 reviewer 配置文件解析；任务来自启动命令的 `--task`。示范只提供给 judge及修复验证，screen不接收。

**这些配置是六种对照条件在 RoboDojo 上的适配，不是原论文协议的逐项复刻。** 机器人、动作原语、judge schema、策略 chunk 长度与原 RoboCasa 不同。原生历史由统一记忆重组，不是原 Qwen provider 的对话会话，也没有冒用其按真实 token usage 触发的 `COMPACT_AT`。原生修复继续使用现有最多4个原语、40个控制步的限制。严格原协议实验使用上面的 `supervise --preset`。

## 1-shot 数据与验证

官方 Spotter v1.0 的 RoboCasa 图像示范包现已下载到本机 `data/fewshot_bank/`，包含 `pi05` 和 `cosmos`，没有 RoboDojo 示范。下载来源、归档 SHA256 和原审批状态保存在 [SOURCE.json](../../../data/fewshot_bank/SOURCE.json)，本次任务的选择及图片校验记录保存在 [validation.json](../../../data/fewshot_bank/validation.json)。这是本机独立数据资源，**不表示 Git 仓库包含图像数据**；新 clone 仍需另行准备示范库。RoboTwin 使用其单独发布的数据包。

示范放在 `data/fewshot_bank/<family>/<task>/<example>/`，沿用原格式：`notes.json` 中 `approved: true`，`exemplar.txt` 含 `[[IMAGE:...]]`，相对图片路径以 bank 根目录为基准。RoboDojo 使用 `family=robodojo` 的独立示范，不借用 RoboCasa/RoboTwin 的坐标和动作。

六组预设的1-shot与原生1-shot都严格检查数量、审批及图片可读性。缺少或损坏示范时报错，不会把0-shot结果记作1-shot。选择仍保留原 Spotter 的同任务→同类→同family回退；同任务缺少示范时可能选相关任务，因此实验应固定库版本并核对实际来源。

原生 `result.json` 记录生效参数和示范来源，`memory.json` 保存交互及judge注释，各 provider 的 `call.json` 记录实际图片附件。原有 shell driver 在日志中记录注入数量；严格选择失败会终止对应运行。

验证覆盖六组预设、原生同步/异步闭环、无screen判定、修复验证、历史选择、示范图片及服务schema。离线测试使用确定性模型与仿真替身；本批真实实验的范围和进行状态见上面的三组 GPT 说明，不代表六组均已运行，也未验证论文成功率。
