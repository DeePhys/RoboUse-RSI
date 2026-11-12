# RoboDojo 监督运行

这条流程让 Pi0.5 执行动作，LLM 按窗口检查任务进展。连续出现风险后，LLM 用当前观测判定是否干预；OpenRSI 执行有限的修复原语，交回策略，再复核一次。执行、筛查和判定是不同角色，筛查与判定可以共用一个模型服务。

Spotter 的 short/full context、1-shot 和无 screener 判定已接入本入口，六份可编辑配置见 [实验配置](EXPERIMENTS.md)。这些新增组合通过离线闭环测试；下述旧实测记录仅对应当时的 Pi0.5 + Codex 配置。

已用 **RoboDojo + Pi0.5 + Codex / `gpt-6-astra`** 实跑检测、干预、交回和复核闭环。最近的抓剪刀轨迹发生两次干预，但最终任务失败；流程可运行与任务成功分别记录。完整过程及模型输入输出见 [监督运行实测案例](../../../docs/examples/supervision-20261031/README.md)。

| 想了解什么 | 对应内容 |
| --- | --- |
| 运行 RoboDojo + Pi0.5 + LLM | 本页的启动步骤与配置 |
| 运行 RoboCasa / RoboTwin 监督实验 | [另一套监督入口](README.md)，参数与本页不同 |
| 筛查、干预和复核实际看到了什么 | [抓剪刀实测案例](../../../docs/examples/supervision-20261031/README.md) |
| 记忆单元与采样方式 | [Memory 指南](../../memory/README.md) |
| 服务定义与角色绑定 | [Services 指南](../../runtime/services/README.md) |

## 启动一条轨迹

以下命令均在项目根目录执行。需要已安装 RoboDojo 仿真依赖并准备任务资产，见 [环境说明](../../../environment/README.md)。本地还需要 Pi0.5 权重、PaliGemma tokenizer、模型环境，以及已登录且可联网的 Codex CLI。

若尚未准备 Pi0.5 独立环境，先按 `environment/model-sources.json` 准备 FlashVLA，再运行 `bash environment/install-pi05.sh`。该脚本安装依赖，不下载权重。模型配置里的 checkpoint 必须匹配 RoboDojo 和 ARX X5。

### 1. 启动策略服务

检查 [模型配置](../../config/models/pi05_flash_robodojo.example.json) 中的本地路径和端口：

| 配置项 | 示例值 | 含义 |
| --- | --- | --- |
| `settings.weights` | `data/checkpoints/pi05-robodojo-step50000` | 本地 checkpoint 目录 |
| `settings.tokenizer` | `data/tokenizers/paligemma` | 已下载的 tokenizer |
| `settings.horizon` | `10` | 每次策略调用返回的执行动作数 |
| `port` | `19120` | 策略服务端口，与仿真命令中的 `--port` 一致 |

在第一个终端运行：

```bash
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 .venvs/pi05/bin/python -m openrsi.cli.main serve policy \
  --config openrsi/config/models/pi05_flash_robodojo.example.json
```

等待服务完成模型加载。离线开关只作用于本地策略服务；监督模型仍需要网络连接。

### 2. 配置筛查与判定模型

为这条轨迹使用一个新的结果目录。下面让两个角色都使用 `xhigh`，与实测案例一致：

```bash
mkdir -p runs/my-supervised-trial
cat > runs/my-supervised-trial/reviewer.json <<'JSON'
{
  "services": {
    "gpt": {
      "adapter": "codex_structured",
      "settings": {"model": "gpt-6-astra"}
    }
  },
  "bindings": {
    "screen": {
      "service": "gpt", "operation": "generate",
      "profile": {"effort": "xhigh"}
    },
    "judge": {
      "service": "gpt", "operation": "generate",
      "profile": {"effort": "xhigh"}
    }
  }
}
JSON
```

`screen` 只输出风险与理由，`judge` 输出继续、修复或停止。共用服务不代表共享对话历史；每次请求由当前证据和记忆重新组装。可通过 `supervision.history` 配置遥测长度和 judge 历史图片保留轮数。

不指定 `--reviewer-config` 时，当前默认值是 **screen=`medium`、judge=`xhigh`**，模型由 `--review-model` 指定。指定配置后，服务与模型以配置文件为准；开启筛查时必须同时提供 `screen` 和 `judge`，无筛查判定可只提供 `judge`。该入口支持 JSON 和 YAML。

配置可添加 `method: {name: window_supervision, settings: {screening: true, screen_every: 1, verify_repairs: true}}`，分别控制是否筛查、每几个执行窗口筛查一次、是否验证修复。下文运行顺序描述默认设置；扩展方式见 [Methods 指南](../../methods/README.md)。

要做 no-screener 实验，设置 `screening: false, judge_without_screen: true`，每个执行窗口直接进入 judge，修复后窗口仍只允许验证。仅设置 `screening: false` 保留原来的“关闭监督”语义。

角色可以绑定不同服务，适配器必须支持本流程的 `prompt / images / schema → 结构化 JSON` 契约。`structured_chat` 对接 Qwen，支持 `enable_thinking: false`；`structured_responses` 对接 GPT Responses；`codex_structured` 使用本机 Codex。三者均有离线接口测试，真实仿真实测记录仍只涵盖上面的 Codex 组合。`chat_http` 的消息合同不同，不能直接替换。

### 3. 启动仿真与监督循环

先按[环境指南](../../../environment/README.md)准备 Python 3.11 / Sim 5.1，再在第二个终端运行。已有 `.venvs/robodojo-cloth` 也可替换下例的 `.venvs/robodojo`。下例中的 `OMNI_KIT_ACCEPT_EULA=YES` 表示已接受 NVIDIA 许可条款；`PATH` 用于让仿真找到虚拟环境中的视频编码工具。

```bash
PATH="$PWD/.venvs/robodojo/bin:$PATH" OMNI_KIT_ACCEPT_EULA=YES \
.venvs/robodojo/bin/python -m openrsi.cli.main serve robodojo \
  --task general_pickup --seed 0 --layout 0 \
  --data-root data/robodojo \
  --results-root runs/my-supervised-trial/trajectory \
  --policy-name Pi05_GPT_xhigh --port 19120 \
  --rollout supervised --max-steps 200 --window-chunks 1 \
  --reviewer-config runs/my-supervised-trial/reviewer.json \
  --enable_cameras --headless \
  --kit_args "--enable isaacsim.replicator.behavior --enable isaacsim.sensors.camera"
```

该配置每个策略 chunk 为 10 步，每个筛查窗口包含 1 个 chunk，因此通常每窗口执行 10 步。`--window-chunks` 不修改策略的 `horizon`。窗口可能因环境结束而不足 10 步；修复原语的控制步数也不固定。

`--max-steps` 同时计入策略和修复步数，且只能收紧 benchmark 原有上限。任务可能在上限之前结束。每条轨迹应使用新目录；模型调用目录不会覆盖已有目录。仿真结束后，独立启动的策略服务仍在第一个终端运行，可自行停止。

## 筛查、干预与复核

```text
Pi0.5 生成动作 → 环境执行一个窗口 → 写入交互记忆
  → screen 检查窗口前后图像、状态与近期摘要
  → 连续两次 risk >= 7
  → 暂停策略推进，重新获取当前观测 → judge
      continue → 继续策略
      stop     → 结束当前回合，由 benchmark 评分
      repair   → 校验计划与预算 → 主线程执行原语
               → 保存反馈、清空策略待执行预测
               → 策略再执行一个窗口 → judge 直接复核
               → 继续策略或停止
```

筛查在后台进行，策略最多超前执行一个窗口。达到边界后等待筛查结果；筛查线程只处理已复制的证据，不调用仿真。判定和修复使用当前状态，而不是直接在旧筛查帧上执行计划。

例如实测的第 4、5 个筛查窗口分别是 30–40、40–50 步；处理第二次报警时，策略已经执行到第 60 步，因此专家看的是第 50、60 步图像。它在第 60 步决定修复，而不是回到第 50 步。全程没有场景回滚。

修复后调用策略 `reset()`，丢弃干预前的待执行预测；这不是重置仿真。策略从修复后的观测重新生成动作。下一窗口绕过普通筛查，直接由 `judge` 复核；复核 schema 只允许 `continue / stop`，计划必须为空，不能立刻再次干预。`continue` 表示允许策略继续，不等于确认修复成功。

### 当前预算与可配置范围

| 项目 | 当前值 / 约束 | 配置位置 |
| --- | --- | --- |
| 策略动作数 | 示例为每 chunk 10 步 | 策略配置 `settings.horizon` |
| 每个监督窗口 | 默认 1 个 chunk | CLI `--window-chunks` |
| 筛查升级条件 | 连续 2 次 `risk >= 7`；低风险清零连续计数 | `WindowSupervisor` 构造参数，当前 CLI 未暴露 |
| 后台超前 | 最多 1 个策略窗口 | 当前 `run_episode()` 的运行方式 |
| 整条轨迹干预次数 | 最多 2 次 | `WindowSupervisor.max_interventions`，当前 CLI 未暴露 |
| 单次修复 | 最多 4 个原语、40 个控制步 | `config/control/supervision.py` |
| 原语 | `nudge / rotate / gripper`，显式选择左右臂 | 判定 schema 与执行桥接 |
| 平移 / 旋转幅度 | 向量范数最多 0.05 m / 0.35 rad | 共享修复约束 |
| 总步数 | benchmark 上限与 `--max-steps` 的较小值 | 仿真入口 |

`nudge` 使用世界坐标系位移，`rotate` 使用世界坐标系旋转向量；`gripper` 使用零 `delta` 和 `open / close`。另一只手臂保持测得的关节状态。执行经过 IK/伺服检查，遇到失败、空抓或超调反馈可提前结束计划；一次原语可能消耗多个控制步。

次数预算耗尽后，仍可筛查和判定，但新的修复建议会被拦截，策略继续执行。回合已经结束时也不会执行新的修复。模型调用超时、非法响应或服务错误会保存诊断并终止运行，不会当作低风险或任务失败评分吞掉。

这里的预算与 RoboCasa/RoboTwin 的 `supervise --action-budget / --max-interventions` 属于不同入口，不能混用参数。

## 模型输入与记忆

| 角色 | 当前证据 | 输出 |
| --- | --- | --- |
| `screen` | 窗口起止步数、任务指令、两端机器人状态、两张相机拼图、近期交互摘要 | `risk`（0–10）与 `reason` |
| `judge` | 当前状态、最近执行交互起点与当前的两张图、近期摘要、触发筛查结果；按配置加入历史判定与示范 | `verdict`、`reason`、`plan` |
| 修复后复核 | 修复后的策略窗口证据、近期摘要，`verification=true` | `continue / stop`，空计划 |

图像包含头部和两只腕部相机，以图中标签识别视角和步数。模型可见本体状态，包括关节、末端位姿及夹爪状态；benchmark 的成功谓词、评分和隐藏物体位姿不进入这些提示。

本路径使用 `InteractionMemory()` 保存完整的策略窗口、修复交互和零动作 judge 注释。未配置历史选项时，`recent_memory` 仍取最近6条执行交互摘要，字段是 `start / end / source / executed / feedback`。`supervision.history.telemetry_chunks` 可改变该长度；普通策略窗口的 `feedback` 为空，修复交互携带执行反馈。筛查与判定也记录在事件和调用文件中。

`keep_recent_turns > 0` 时，judge 还接收首轮及近期判定的图片和决定，较旧轮保留截短文本；screen 不接收 judge 历史与示范。此选择不采用 ICL 时间采样或 GAP，也不发送完整策略动作数组。运行时从进程内统一记忆取上下文，`memory.json` 是结束时的导出文件。旧默认配置第77步的输入见 [案例中的复核请求](../../../docs/examples/supervision-20261031/README.md#修复后的复核)。

## 结果与文件

按上述目录运行后：

| 位置 | 内容 |
| --- | --- |
| `trajectory/supervision/result.json` | 终止原因、控制步数、窗口数、干预数、模型调用数、记忆单元数与任务是否成功 |
| `trajectory/supervision/events.jsonl` | `policy_window / screen / judgment / repair / verification` 及预算、错误事件 |
| `trajectory/supervision/NNN-screen/`、`NNN-judge/` | `prompt.txt`、`schema.json`、`output.json`、`call.json`、图片与模型诊断日志 |
| `trajectory/supervision/observations/` | 带步号的机器人状态 JSON 和相机拼图 |
| `trajectory/supervision/memory.json` | 策略与修复的统一 `MemoryUnit` 导出 |
| `trajectory/supervision/bindings.json` | 本次角色绑定与操作描述 |
| `trajectory/eval_result/` | benchmark 原生 `_result.json` 和各相机视频 |

`NNN` 是筛查与判定共用的模型调用序号，不是控制步数；修复后复核也保存在 `NNN-judge/`。`feedback.ok=true` 只说明修复计划执行反馈正常，不能替代 benchmark 的任务评分。

生成本地视频、关键帧和筛查曲线：

```bash
.venv/bin/python -m openrsi.cli.main evaluation.records supervision runs/my-supervised-trial
```

参数是包含 `trajectory/` 的父目录。输出位于 `visualization/`，包括 `three-cameras.mp4`、`keyframes.jpg`、`screening.png`，并生成 `summary.json`。视频由已记录观测帧合成，不代表实际运行的墙钟时间。加 `--audit` 会额外调用模型做事后审查；它不属于在线筛查，也不会修改原来的动作或分数。

## 实测结果与实现位置

2026-10-31 的 `general_pickup` 实测要求“把薄荷绿色剪刀拿起 10 cm”：

| 统计 | 结果 |
| --- | --- |
| 总控制步数 | 200 = 183 策略步 + 17 修复步 |
| 策略窗口 / 记忆单元 | 19 / 21（19 个策略窗口 + 2 次修复） |
| 在线模型调用 | 23 = 15 次筛查 + 6 次普通判定 + 2 次修复后复核 |
| 修复与复核 | 60→67，77 步复核；107→117，127 步复核 |
| 预算拦截 | 157、177、197 步，共 3 次 |
| 最终结果 | `benchmark_terminal`，score=0，success=false |

两次修复都释放或撤离了模型判断为错误目标的物体，但交回后策略仍再次接近错误目标。这条记录证明监督调度与预算约束走通，不证明干预提高了成功率。

| 职责 | 文件 |
| --- | --- |
| 窗口执行、异步资源、记忆与交回 | `orchestration/supervision/runner.py` |
| 输入证据与提示组装 | `memory/context/window_review.py` |
| 可替换的窗口流程 | `orchestration/workflows/window_supervision.py` |
| 筛查输出与风险门控 | `evaluation/detection/window_review.py`、`orchestration/rules.py` |
| 判定、计划校验与复核约束 | `orchestration/recovery/planning/window_review.py` |
| 结构化模型调用 | `integrations/providers/codex_structured.py` |
| 原语调用与实际仿真动作 | `execution.tools.ModelAPI.execute_plan`、`orchestration/recovery/execution/robodojo_supervision.py` |
| Pi0.5 模型加载与推理 | `integrations/models/pi05_flash.py` |

运行编排由 OpenRSI 实现，第三方仅提供模型和 benchmark；不导入 Spotter 或 RoboICL 方法包。当前原生修复分支未接入 VLA 委托修复、多轮交互规划、在线经验学习或完整像素反投影规划。监督另一个 LLM 执行的通用闭环也尚未由这条轨迹验证。
