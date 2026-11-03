# HexaShell in OpenRSI v0.2

HexaShell 作为独立的 `method.name: hexashell` 接入 `user/xzx/openrsi_v0.2` 的方法注册表，使用共用的 RoboDojo host、原生控制器、评分和运行目录。模型通过持续的 shell 会话调用 `robo`，读取 RGB、相机标定、本体状态与原版手册。它不调用 OpenRSI 的 ICL 策略、深度定位、VLA、MCP 或经验检索。

上游 [HexaFuture/HexaShell](https://github.com/HexaFuture/HexaShell/tree/d1a2a24dc4c528a652b359fd689398530ef941d8) 以 Git 子模块固定到 `d1a2a24dc4c528a652b359fd689398530ef941d8`，工具源码不改写。上游未公开 server、agent 容器或工具演化循环；这里是根据 [EpisodeAPI 合约](../third_party/HexaShell/interface/EpisodeAPI.md) 重建的执行器，复用公开的冻结工具、recipe 和 notes，不声称复现作者私有 harness 或论文成绩。Apache-2.0 许可证保留在子模块及 [licenses](../licenses/HexaShell-Apache-2.0.txt)。

## 范围

- 按 `tasks/<task>/enabled_tools.txt` 加载 34 个非 Open 任务的公开工具，任务工具优先于同名共享工具。`_random` 使用基础任务的工具、recipe 和 notes；`swap_blocks` 在该冻结提交中没有 notes，保持缺省。
- 所有 34 个 profile 的加载和命令注册均有离线测试。这不是 34 个任务的物理执行或成功率验证；实际场景仍需安装相应资产。
- 八个 Open 任务另需 `goto / reach / Python session` 执行接口，本版明确拒绝这些 profile，不静默替换成别的方法。
- 模型只读取独立工作目录中的公开接口和观测；工具源码、benchmark 资产、隐藏状态、任务评分和历史运行留在宿主进程。
- 保留 60 次计预算命令、25 Hz 关节轨迹与原生动作步数限制。只读命令不扣次数且不能调用运动接口；非法参数在未执行动作时不扣次数，已经发生的动作和开销不回滚。

## 安装

先按 [环境指南](../environment/README.md) 安装 RoboDojo 环境、应用仓库已有兼容补丁并准备任务资产。叠衣服需要 Isaac Sim 5.1 的布料环境；不能用缺少 `SingleClothPrim` 的 Sim 6 替代。

```bash
git submodule update --init --recursive third_party/HexaShell third_party/RoboDojo
python -m pip install -e '.[runtime,hexashell]'

# HexaShell 工具在仿真解释器中运行，也需要这些依赖。
.venvs/robodojo-cloth/bin/python -m pip install -e '.[runtime,hexashell]'
python environment/apply-compat.py
python environment/setup-benchmarks.py
```

运行模型需要 Linux、bubblewrap、可用的 Codex CLI 及其本机登录状态。本接入的 CLI 参数按 `codex-cli 0.155.0-alpha.16.3` 核对；启动前会检查 `--ignore-user-config / --ignore-rules / --ephemeral / --json`。非交互会话和 JSONL 语义见 [官方文档](https://learn.chatgpt.com/docs/non-interactive-mode)。不同 CLI 版本仍需验证权限配置的兼容性。

配置在 [hexashell.example.json](../openrsi/config/hexashell.example.json)，包括模型、推理等级、墙钟上限和工具来源。路径相对于配置文件；复制配置到其他目录后应修改相对路径。配置不接受密钥字段。CLI 在隔离命名空间中复用原路径上的认证文件，模型工具的网络关闭，用户项目配置与规则不加载。

`agent_python_packages` 可指定为系统 `/usr/bin/python3` 单独安装的科学计算依赖目录，该目录只读提供给模型 shell。它与仿真解释器的依赖分开，默认不挂载。不得把包含 benchmark 或其他项目的整个环境放进这个目录。

## 运行

```bash
# 不启动仿真或模型；核对固定源码、任务与启动参数
python -m openrsi hexashell --task fold_clothes --dry-run

# 实际导入该任务的原版工具；无需 GPU、模型或数据集
python -m openrsi hexashell --task pack_objects_into_box --check

# 真实场景和三路 RGB，仅观测，不调用模型或评分
python -m openrsi hexashell --task fold_clothes --capture-only \
  --data-root data --sim-python .venvs/robodojo-cloth/bin/python \
  --output runs/hexa-capture-001

# 完整模型控制回合；模型服务会产生用量
python -m openrsi hexashell --task fold_clothes --variant standard \
  --seed 0 --layout 0 --gpu 0 --data-root data \
  --sim-python .venvs/robodojo-cloth/bin/python \
  --output runs/hexa-fold-001

# random 布局使用相同的基础任务 profile
python -m openrsi hexashell --task fold_clothes --variant random \
  --seed 0 --layout 0 --output runs/hexa-fold-random-001

# 复用框架的 YAML 启动入口
python -m openrsi launch --config openrsi/config/launch/hexashell.yaml --dry-run
python -m openrsi launch --config openrsi/config/launch/hexashell.yaml
```

每次使用全新的输出目录。`--max-steps N` 仅用于收紧动作预算的短测，不能放大原生上限；短测不计为完整评测。保持冻结工具默认运动时序，不设置 `HEXASHELL_JOINT_SPEED / HEXASHELL_JOINT_ACCEL`。需要定制配置时通过 `--config` 指定本地文件。

底层使用现有 `serve robodojo --rollout hexashell --agent-config ...`，目前选择 `eval` backend。标准 `run_eval()` 仍负责注册 reward/score、任务支持臂预操作、最终报告和视频。HexaShell 执行实际关节目标；TCP 局部 X 偏移为 0.145 m，夹爪 1 为开、0 为闭。

## 记录与评测

输出根目录包含 `invocation.json`、`simulator.log`、`result.json`；`hexashell/` 中保存：

- `method.json`：冻结来源、配置、实际任务、命令列表、提示/手册哈希和动作预算。
- `INTERFACE.md / prompt.txt`：该回合实际输入模型的文本。
- `obs/ / observations/`：最新与逐命令观测，包含三路 RGB 和相机参数，不包含深度或真值。
- `commands.jsonl / actions.jsonl`：命令参数、状态码、实际步数和逐步关节指令。
- `agent-events.jsonl / agent-stderr.log / agent-exit.json`：模型事件、退出状态和可用用量；缺失终端用量保持未知。
- `benchmark-result.json / result.json`：框架结果和原生 `_result.json` 的路径、SHA-256、分数。原生报告和视频位于同一运行根目录下的 `eval_result/`。

`completed` 表示流程完成，`scored` 表示取得评分，`success` 只来自原生 benchmark。模型退出报错、墙钟超限和中断记录为未完成/未评分，不能记作普通 0 分失败。`capture-only` 完成时仍为 `scored: false, success: null`。正常 `done`、命令/动作预算结束或模型正常提前结束会保留原生终局判定及结束原因；工具 `plan_ok` 或模型自述不代表任务成功。

## 扩展位置与验证

`methods/workflows/hexashell.py` 仅决定启动、取命令、执行、结束的顺序；`core.workflows.ShellContext` 定义上下文。执行、超时、命令去重和记录在 `runtime/hexashell.py`；公开 API、工具加载、参数解码和模型进程隔离在 `integrations/hexashell/`。新增方法可复用此上下文，而不必复制仿真启动器。

```bash
python -m pytest tests/test_hexashell_adapter.py tests/test_hexashell_workflow.py -q
python -m pytest -q
```

未初始化 HexaShell 子模块或未安装可选工具依赖时，相应测试会明确跳过；完整验证应安装上述 extras。具体实测范围与限制见 [本分支验证记录](hexashell-validation-20261103.json)。
