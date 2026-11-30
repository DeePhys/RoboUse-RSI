# Spotter 监督实验配置

本文介绍六种监督条件的配置、示范要求与结果比较。来源版本见 [Spotter 来源说明](../../../THIRD_PARTY_NOTICES.md#spotter)。运行前按对应 benchmark 的监督指南准备模型、环境和服务；运行不依赖原 Spotter 仓库。

## RoboCasa / RoboTwin

`supervise` 提供六个显式预设：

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
python -m robouse_rsi supervise pi05 OpenSingleDoor:500:0 --preset qwen-short --preflight
python -m robouse_rsi supervise pi05 OpenSingleDoor:500:0 --preset qwen-short --arm treat
```

`pi05` 和 `cosmos` 对应 RoboCasa，`robotwin` 对应 RoboTwin。原六行表来自 RoboCasa；迁移到 RoboTwin 使用其单独的默认值，不代表复现 RoboCasa 表格。

所有预设固定同步监督、禁止 rewind、步数倍率1.8、关闭学习；Qwen 修复思考设为0。full context 的 KEEP/COMPACT 为 RoboCasa 20/110000、RoboTwin 10/40000；TEL 为 Cosmos 40、π0.5 10、RoboTwin 10。short context 同时改变上下文、确认和干预预算，不能仅改历史长度就称为原条件。

预设拒绝冲突的显式 CLI 参数和算法环境变量，且检查 `environment/env.sh` 是否覆盖了这些值。机器路径、服务地址、凭据和示范库路径仍由现有服务配置负责。自定义实验可不传 `--preset`，保留原入口的行为。未指定 run 名时，各预设使用不同名称；重复运行仍应指定新的 `--experiment-name`。

GPT 预设走原 `api` 通道，凭据由 `OPENAI_RESPONSES_URL` / `OPENAI_API_TOKEN_FILE` 等现有 provider 设置提供。使用本机 Codex 可以做自定义 `--engine codex --model gpt-6-astra --execution sync` 实验，但它的调用协议与 API 预设不同。

## RoboDojo 原生适配

原生入口继续使用 `serve robodojo --rollout supervised --reviewer-config FILE`。六个配置文件位于 `robouse_rsi/recipes/experiments/`：

| 条件 | reviewer 配置 |
| --- | --- |
| Qwen short | [spotter_robodojo_qwen_short.yaml](../../recipes/experiments/spotter_robodojo_qwen_short.yaml) |
| Qwen full | [spotter_robodojo_qwen_full.yaml](../../recipes/experiments/spotter_robodojo_qwen_full.yaml) |
| Qwen 1-shot | [spotter_robodojo_qwen_one_shot.yaml](../../recipes/experiments/spotter_robodojo_qwen_one_shot.yaml) |
| GPT with screener | [spotter_robodojo_gpt_screen.yaml](../../recipes/experiments/spotter_robodojo_gpt_screen.yaml) |
| GPT no screener | [spotter_robodojo_gpt_no_screen.yaml](../../recipes/experiments/spotter_robodojo_gpt_no_screen.yaml) |
| GPT 1-shot | [spotter_robodojo_gpt_one_shot.yaml](../../recipes/experiments/spotter_robodojo_gpt_one_shot.yaml) |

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

示范库需要另行下载或准备，仓库不包含模型权重和示范图片。不同 benchmark 的示范分别存放并独立验证。

示范放在 `data/fewshot_bank/<family>/<task>/<example>/`，沿用原格式：`notes.json` 中 `approved: true`，`exemplar.txt` 含 `[[IMAGE:...]]`，相对图片路径以 bank 根目录为基准。RoboDojo 使用 `family=robodojo` 的独立示范，不借用 RoboCasa/RoboTwin 的坐标和动作。

六组预设的1-shot与原生1-shot都严格检查数量、审批及图片可读性。缺少或损坏示范时报错，不会把0-shot结果记作1-shot。选择仍保留原 Spotter 的同任务→同类→同family回退；同任务缺少示范时可能选相关任务，因此实验应固定库版本并核对实际来源。

每轮请求、图片和模型输出保存到统一实验记录；生效的监督参数和示范来源写入 episode 的 `result.json` 的 `metrics.supervision`。训练数据按公共导出规则生成，运行时界面读取同一套记录。

## 多运行比较

建立 JSON 清单：`{"runs": ["run-a", "run-b"]}`，路径相对于清单。

```bash
python -m robouse_rsi analysis supervision-compare --manifest comparison.json
python -m robouse_rsi ui runs
```

前者生成清单同名 HTML，比较结束状态、成功判定和各角色调用数；后者查看每轮交互、图像和控制数据。

比较时固定任务、种子、策略权重与预算，并分别记录模型调用协议。配置名称表示实验条件，论文成功率需要通过相应任务集上的实际运行验证。
