# PyRUA-Lean in OpenRSI v0.2

本分支在 HexaShell 接入提交 `05de8639652c2c842840cfaf0f38884f0225f75c` 上新增独立方法 `pyrualean`。它运行 PyRUA-Lean 的公开 RoboDojo **在线 Python cells baseline**：模型连续编写 Python，调用 `robo` 的感知、运动和夹爪接口；变量与函数在 cell 间保留。

上游 [DAGroup-PKU/PyRUA-Lean](https://github.com/DAGroup-PKU/PyRUA-Lean/tree/a8ed9fab9084c971d684136faf6d21e1afabd5b0) 作为未修改子模块固定在 `a8ed9fab9084c971d684136faf6d21e1afabd5b0`。使用原版 `play_episode`、`ArmToolkit`、RGB robot、Bridge、运动学、SAM3 包装、知识文本和提示构建器。Apache-2.0 与 NOTICE 同时保留于子模块和 [licenses](../licenses/)。

本接入不运行上游另一方法 PyRUA-RSI 的离线任务程序，也未接入其 LIBERO、RoboTwin、RoboCasa、RoboColiseum 或模型训练流程。上游论文/排行榜成绩不能转记为本分支成绩。

## 与框架的接线

```text
openrsi pyrualean / launch YAML
  → 共用 serve robodojo --rollout pyrualean
  → 原生 run_eval：奖励注册、支持臂初始化、场景判定、报告和视频
  → PyRUALeanWorkflow（native_policy 上下文）
  ↔ 独立策略 Python 进程，私有 socket 传递观测和关节动作
  → 原版 PyRUA-Lean Bridge + play_episode + cells + robo
  → OpenAI 兼容 Chat Completions 模型接口
```

仿真与所有 `get_obs / take_action` 留在主线程。策略进程使用自己的 Python 环境，可被墙钟预算独立终止。复用原版方法，不把 HexaShell 的工具、recipe、命令预算或 OpenRSI 的 ICL/记忆检索插入 PyRUA-Lean。

输入严格筛选为三路 RGB、双臂关节/夹爪/末端位姿和公开任务说明；额外状态只有实际步数、步数上限、task、seed、layout、图像滞后标志。不转发深度、相机矩阵、物体真值或任意 `additional_info`。RGB 几何与相机模型由上游自己计算。终局判定仅在回合结束后交给上游，用于收束记录。

动作使用上游的双 X5 关节目标和归一化夹爪开度，经原生 `take_action` 执行。OpenRSI 不重做 IK、不平滑或改写轨迹；只校验字段、维数、有限数值、调用去重和真实步数。上游 Python sandbox 的限制也原样保留：它不是可以保证隔离恶意 Python 的安全边界；独立策略进程不持有仿真对象。

## 安装

先按 [环境指南](../environment/README.md) 安装 RoboDojo、对应任务资产和仓库兼容补丁。`fold_clothes` 需要 Isaac Sim 5.1 布料环境。保持策略与仿真环境独立，SAM3 不装入 Isaac Sim 环境。

```bash
git submodule update --init --depth 1 third_party/PyRUA-Lean
git submodule update --init --recursive third_party/RoboDojo

python3.11 -m venv .venvs/pyrualean
.venvs/pyrualean/bin/python -m pip install -e '.[runtime,pyrualean]'
```

完整运行还需在 `.venvs/pyrualean` 安装匹配的 CUDA PyTorch/torchvision，以及上游使用的 SAM3。下面沿用上游安装脚本的约束：先保留已安装的 torch/torchvision 版本，再装冻结 SAM3 源码。PyRUA-Lean 本身无需 VLA 权重或 RPent/XPolicyLab 服务。

```bash
# 先安装与你的 GPU/CUDA 匹配的 torch 与 torchvision，再执行：
.venvs/pyrualean/bin/python - <<'PY' > .venvs/pyrualean/sam3-constraints.txt
from importlib.metadata import version
for name in ('torch', 'torchvision'):
    print(f'{name}=={version(name)}')
print('numpy>=1.26,<2')
print('opencv-python-headless<4.12')
PY
.venvs/pyrualean/bin/python -m pip install \
  -c .venvs/pyrualean/sam3-constraints.txt \
  'sam3 @ git+https://github.com/RLinf/sam3.git@c1f6b1e83967c912f675d8975d437ccdc41e17d8' \
  einops pycocotools psutil
```

准备合法取得的 `facebook/sam3` checkpoint，通过 `SAM3_CHECKPOINT_PATH` 或配置中的 `sam3_checkpoint` 指定。现有 OpenRSI 权重清单中的 `data/checkpoints/sam3/sam3.pt` 可以复用。不要把下载产物放进冻结源码子模块；启动前会拒绝有源码漂移的 checkout。

## 模型和配置

[pyrualean.example.json](../openrsi/config/pyrualean.example.json) 默认与上游 RoboDojo adapter 的核心设置一致：`cells / robodojo_xpl_rgb / no-vla / on-demand / pure`，100 个工具决策、5400 秒、8192 输出 token、20 次无工具回复提醒、`reasoning_effort: high`。所有路径相对于配置文件，`policy_python` 默认 `.venvs/pyrualean/bin/python`。复制到其他目录后要调整相对路径。

这里使用上游的 OpenAI 兼容 HTTP runtime，**不使用 HexaShell 的 Codex CLI 登录状态**。`base_url` 依次取配置、`PYRUALEAN_BASE_URL`、`OPENAI_BASE_URL`，最后默认 OpenAI `/v1` 地址；密钥只读取 `api_key_env` 指定的环境变量，默认 `OPENAI_API_KEY`。配置文件不接受 `api_key` 等密钥值；URL 也不接受凭据、query 或 fragment。

```bash
export OPENAI_BASE_URL=https://YOUR_API_HOST/v1
# 在当前终端或密钥管理工具中配置 OPENAI_API_KEY；不要写入仓库。
export SAM3_CHECKPOINT_PATH=/absolute/path/to/sam3.pt
```

使用能接收图像和 `python / finish` function calling 的模型。网络请求、消息结构和反馈内容由原版 `run_openai_agent` 负责。上游对可恢复 HTTP 错误的请求重试保留；OpenRSI 不自动重启回合，`max_attempts=1`。

## 运行

```bash
# 固定来源和命令预览，不加载 GPU、SAM3 或模型
.venvs/pyrualean/bin/python -m openrsi pyrualean --task fold_clothes --dry-run

# 在配置的策略解释器中导入上游；报告 SAM3 是否安装，不加载权重
.venvs/pyrualean/bin/python -m openrsi pyrualean --check

# 真场景观测、原版 task card 与 prompt；不运行 SAM3/模型/动作，不评分
.venvs/pyrualean/bin/python -m openrsi pyrualean --task fold_clothes --capture-only \
  --data-root data --sim-python .venvs/robodojo-cloth/bin/python \
  --output runs/pyrua-capture-001

# 在线模型回合，产生模型服务用量；standard/random 使用同一通用方法
.venvs/pyrualean/bin/python -m openrsi pyrualean --task fold_clothes --variant standard \
  --seed 0 --layout 0 --gpu 0 --data-root data \
  --sim-python .venvs/robodojo-cloth/bin/python --output runs/pyrua-fold-001

.venvs/pyrualean/bin/python -m openrsi pyrualean --task fold_clothes --variant random \
  --seed 2 --layout 0 --output runs/pyrua-fold-random-001

# 框架统一 YAML 启动入口
.venvs/pyrualean/bin/python -m openrsi launch --config openrsi/config/launch/pyrualean.yaml --dry-run
.venvs/pyrualean/bin/python -m openrsi launch --config openrsi/config/launch/pyrualean.yaml
```

每回合使用全新输出目录。`--max-steps N` 仅能收紧原生上限，用于短测；不算完整任务评测。seed 选择原生布局集 0/1/2，layout 保持精确 ID；任务是否有 random 版本取决于安装的 RoboDojo 任务与资产。

`--check` 只是导入检查；`sam3_installed: false` 时仍可 capture，但完整运行会拒绝启动。它不证明权重、CUDA、远程模型或仿真已经可用。SAM3 和 Isaac Sim 都占用 GPU，请为二者留出显存。

## 记录和结果口径

输出根目录保留 `invocation.json / simulator.log / result.json`，`pyrualean/` 保留：

- `method.json`：上游提交、配置、真实任务/seed/layout、原生预算、观测与反馈模式。
- `initial-observation.json / arrays/`：策略实际可见的初始输入；没有深度或隐藏状态。
- `actions.jsonl / progress.json`：每条实际派发、前后步数、错误和墙钟。已发生的动作不因后续错误回滚。
- `policy-process.json / policy.log`：独立进程启动与诊断。
- `upstream/`：原版 `prompt.txt / card.json / steps/ / calls.jsonl / tool_turns.json / messages.json / openai_events.jsonl / result.json`，保留 Python cell 与选择性图像反馈。
- `upstream/dependencies.json`：OpenRSI 补充记录的实际 Python/包版本、可用的安装源码提交，以及完整运行所用 SAM3 checkpoint 路径、大小和 SHA-256。
- `policy-result.json / result.json`：上游终局与 OpenRSI 终局分开保存；原生 `_result.json`、SHA-256、分数由共享报告接线核对。

`completed` 是流程完成，`scored` 是取得有效判定，`success` 仅来自原生 benchmark。模型 `finish(status='success')` 不会覆盖原生失败。正常 cell/动作预算耗尽按当前场景判定；模型服务错误、纯 Python 卡死、墙钟到期、策略崩溃或报告不一致保持未评分，`success: null`。capture 始终不评分。原生报告与视频由 `run_eval()` 保存；中断时不能保证有完整原生视频，已经写出的动作、cell 和观察文件保留。

保留上游报告的 token 计数供追踪；上游会把缺失的 usage 字段补零，因此该字段单独不能证明实际零消耗。实际账单未知，不把测试替身返回的用量当作真实模型费用。

## 验证和扩展

流程算法在 `methods/workflows/pyrualean.py`，上下文在 `core/native_policy.py`，进程/预算/动作记录在 `runtime/pyrualean.py`，冻结源码与桥接在 `integrations/pyrualean/`。HexaShell 与 PyRUA-Lean 共同使用 `runtime/hosts/native_episode.py` 保存原生报告，方法自身保持独立。

```bash
.venvs/pyrualean/bin/python -m pytest tests/test_pyrualean.py -q
python -m pytest -q
```

新增测试使用真实上游 cells、Bridge、IK 和 HTTP agent，显式替换模型、SAM3 网络与物理环境，另有无替换的策略进程 capture 检查。没有初始化子模块或安装可选依赖时会明确跳过相关测试。实测范围与限制见 [本分支验证记录](pyrualean-validation-20261104.json)，不把接口测试当作物理成功率复现。
