# RSI 对照实验：冻结经验能否帮助新布局上的执行？

在 LIBERO-PRO 的 `libero_10_swap` task 0 上，用 seed 0 探索，把观察到的经验保存为 Skills/Lessons。随后比较同一测试布局上的两次独立执行：一次读取空快照，另一次读取探索产生的快照。两组共用 EmbodiedEVO 的控制方式、模型、测试指令和工具预算。这个短实验用于检查知识传递及其成本；估计成功率需要更多成对的测试场景。

[文档索引](README.md) · [可运行的配置生成示例](examples/paired_knowledge.py) · [Campaign 阶段与记录](research-workflows.md)

## 安装环境

从源码仓库根目录执行。仿真需要 Linux、可用的 MuJoCo/EGL 渲染环境和 LIBERO-PRO 场景资产。模型使用[EmbodiedEVO 运行配置](../robouse_rsi/methods/embodied_evo/runtime.yaml)中的 `codex_structured`，默认模型为 GPT-6 Astra；正式执行需要本机的 Codex CLI 已登录且可使用所选模型。模型直接生成控制代码，这个示例无需 VLA checkpoint。

```bash
bash environment/install.sh --env libero-pro
```

## 生成配置与预览

在同一终端设置输出目录，生成配置并预览四个阶段。

```bash
sim_python=.venvs/libero-pro/bin/python
pair=runs/paired-knowledge-seed1
"$sim_python" docs/examples/paired_knowledge.py "$pair" --test-seed 1
"$sim_python" -m robouse_rsi campaign --config "$pair/campaign.json" --output "$pair/run" --dry-run
```

生成器从[随库方法配置](../robouse_rsi/methods/embodied_evo/settings.yaml)生成完整 campaign 和空对照快照，要求 `$pair` 为新目录。预览应依次出现下面四个阶段：

| 阶段 | 场景 | 可读取的经验 | 产物 |
| --- | --- | --- | --- |
| `control` | task 0，seed 1 | 空快照，测试期间只读 | 无经验组的原生判定 |
| `explore` | task 0，seed 0 | 本次实验的可写工作区 | Agent 根据执行反馈写入 `skills/` 或 `lessons/` |
| `freeze` | 无仿真 | 读取探索产物 | 固定文件和内容哈希；若无产物，campaign 在这里停止 |
| `with-knowledge` | task 0，seed 1 | 冻结的探索快照，测试期间只读 | 有经验组的原生判定 |

固定源码中该任务有 50 个初始状态，示例预留索引 0 用于探索，可用测试 seed 为 1–49。默认测试 seed 1 的两组都应得到 `reset_id=1`。

## 运行配对实验

两次测试各自创建新模型会话、Python 工作区和仿真环境。示例设置仿真上限 40 步、决策上限 12、工具调用上限 12；完整预算以预览的两个测试 stage 为准。正式执行会启动仿真并调用模型：

```bash
MUJOCO_GL=egl PYOPENGL_PLATFORM=egl "$sim_python" -m robouse_rsi campaign \
  --config "$pair/campaign.json" --output "$pair/run"
```

## 读取结果与成本

查看 `run/campaign.json` 中的 `trials`，分别取 `control` 和 `with-knowledge` 的 `success`。顶层 `evaluation` 只汇总显式绑定已冻结知识的测试，计算配对结果时需要读取两行 trial。若仿真或服务中断，保留 `status` 和空判定；单独统计双方均已计分的测试对。

```bash
"$sim_python" - "$pair/run/campaign.json" <<'PY'
import json
import sys

with open(sys.argv[1]) as f:
    report = json.load(f)
for trial in report["trials"]:
    if trial["stage"] in ("control", "with-knowledge"):
        print(trial["stage"], trial["status"], trial["success"], trial["directory"])
PY
```

- **检查是否真的传入经验。** 比较 `empty-snapshot/knowledge.json` 和 `run/knowledge/shared/frozen/knowledge.json` 的 `files` 与 `sha256`。再打开两组 trial 的第一条模型请求，核对传入的 `frozen_knowledge`。探索会话的变量和历史不会随快照传入测试。
- **比较效果。** 先核对两组的 suite、task、seed、初始场景标识和预算，再比较原生判定。换用其他未参与探索的初始状态时，使用新的输出目录。若要衡量**同一份经验**在多场景上的效果，应固定一次探索的快照及哈希，对每个测试场景配一个空快照对照；重复运行整个示例会重新产生经验。
- **比较成本。** 在每个 trial 的运行目录查看回合耗时、LLM/VLM 请求数、输入 Token、缓存输入 Token、输出 Token。分别报告两组测试成本，并单列 `explore` 的成本。模型未报告的用量记为缺失，累计会话用量按记录规则去重。[运行记录格式](../robouse_rsi/runtime/RECORDING.md)

这个例子验证同一任务跨初始状态的经验复用。若研究跨任务迁移，探索任务与测试任务也应分别列出。
