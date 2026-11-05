# Python cells 控制（PyRUA-Lean 参考预设）

模型通过 `python` 工具编写并执行代码，跨轮保留变量和函数，调用 RGB 感知、运动和夹爪原语；通过 `finish` 结束。预设入口为 `openrsi pyrualean`，进程协调流程名为 **`native_policy`**。

公开实现已按职责迁入 OpenRSI，不依赖 PyRUA-Lean 子模块或它的 transcript 存储。参考 [PyRUA-Lean a8ed9fa](https://github.com/DAGroup-PKU/PyRUA-Lean/tree/a8ed9fab9084c971d684136faf6d21e1afabd5b0) 的 RoboDojo **在线 cells baseline**；不含离线 PyRUA-RSI、自进化训练或其他 benchmark 的适配。授权与修改说明见 [Apache-2.0](../licenses/PyRUA-Lean-Apache-2.0.txt)、[NOTICE](../licenses/PyRUA-Lean-NOTICE.txt)。

## 准备与启动

先完成 [RoboDojo 环境配置](../environment/README.md)，策略进程独立于 Isaac Sim。安装与机器 CUDA 匹配的 PyTorch/torchvision，以及 SAM3；通过 `SAM3_CHECKPOINT_PATH` 指定已合法取得的权重。预设不需要 VLA 权重。

```bash
python3.11 -m venv .venvs/pyrualean
.venvs/pyrualean/bin/python -m pip install -e '.[runtime,pyrualean]'
# 在该环境安装匹配的 torch/torchvision，再安装参考实现使用的 SAM3：
.venvs/pyrualean/bin/python -m pip install \
  'sam3 @ git+https://github.com/RLinf/sam3.git@c1f6b1e83967c912f675d8975d437ccdc41e17d8' \
  'numpy>=1.26,<2' 'opencv-python-headless<4.12' einops pycocotools psutil

export SAM3_CHECKPOINT_PATH=/absolute/path/to/sam3.pt
# OPENAI_API_KEY 通过本地环境或密钥管理器设置，不写入配置文件。
# 如用兼容服务，可设置 OPENAI_BASE_URL=https://YOUR_API_HOST/v1

python -m openrsi pyrualean --task fold_clothes --dry-run
python -m openrsi pyrualean --check
python -m openrsi pyrualean --task fold_clothes --capture-only \
  --sim-python .venvs/robodojo-cloth/bin/python --data-root data/robodojo
python -m openrsi pyrualean --task fold_clothes --seed 0 --layout 0 \
  --sim-python .venvs/robodojo-cloth/bin/python --data-root data/robodojo
```

[配置文件](../openrsi/config/pyrualean.example.json) 包括策略解释器、模型、API 地址、密钥环境变量名、SAM3 权重和预算。默认 100 次工具决策、5400 秒、8192 输出 token、`reasoning_effort: high`，不自动重启回合。需要模型支持图像和 Chat Completions function calling；这个 HTTP 入口需要独立 API 额度。也可以显式设置 `model_transport: "codex"`，使用本机已登录的 Codex 结构化接口；该模式无需 API 密钥，每轮提供完整逻辑对话并取得一个工具决策，仍由 OpenRSI 的持久 cells 执行代码。模型服务不同，须作为实验变量记录，不能宣称与原 HTTP 服务输出等价。`max_tokens` 仅适用于 HTTP 请求；两种模式均遵守工具轮数、请求超时与总时间预算。

路径相对配置文件解析。`--check` 只验证导入，不加载 GPU、权重或访问模型；`--capture-only` 不加载 SAM3/模型，不评分。`--max-steps N` 可收紧原生步数预算用于短测。默认输出采用统一实验命名，也可通过 `--output` 指定新目录。

## 数据流与职责

```text
native_policy 流程 ↔ 策略子进程 ↔ code_dialogue 多轮对话
  → Chat Completions 请求 → python / finish 工具调用
  → 持久 cells → 感知 / IK / 运动原语
  → 私有 socket → 仿真主线程 → RoboDojoCodec → 原生控制
  → 工具文本反馈 + 按需图像 → 下一轮模型请求
```

| 职责 | 位置 |
| --- | --- |
| 进程协调流程、代码对话顺序 | `methods/workflows/native_policy.py`、`code_dialogue.py` |
| 代码执行、deadline、模型重试与反馈 | `runtime/code_execution/` |
| 模型工具与图片 wire 编码 | `integrations/providers/code_protocol.py` |
| 生命周期、超时、主线程仿真调度 | `runtime/pyrualean.py`、`runtime/native_policy/` |
| cells 状态与原语 | `components/tools/python_cells/` |
| 运动学、RGB 几何、提示拼装 | `components/actions/x5_kinematics.py`、`components/perception/rgb_geometry.py`、`components/context/code_prompt.py` |
| HTTP、SAM3、socket、benchmark 观测转换 | `integrations/providers/code_chat.py`、`integrations/models/sam3_local.py`、`integrations/transport/native_policy.py`、`integrations/benchmarks/observations/python_cells.py` |

策略只接收三路 RGB、双臂本体状态、公开任务说明和预算等运行元数据，不接收深度、物体真值或隐藏评分。相机几何沿用参考实现的 RGB 假设。所有仿真操作留在主线程；策略进程可被超时终止。Python 内部的 import/builtin 限制不是恶意代码安全隔离边界。

## 保存与判定

沿用 [统一记录与 UI](experiment-recording-and-ui-brief.md)，不产生第二套 `messages.json / transcript / actions.jsonl`。每次真实模型请求与响应合并为对话记录；Codex 模式记录其实际提示、图像、结构化结果和原生 usage，不伪装成 HTTP 请求，多模态内容存为附件链接；工具的输入、输出、返回图像和错误进入诊断事件，图像反馈仍会出现在真实的下一轮请求中。原始服务 usage 保留，缺失不冒充零消耗；参考方法汇总中的缺失补零仅供内部统计。

机器人动作与观测通过共享 RoboDojoCodec 记录，使用相同三视图、控制频率、LeRobot 导出和训练资格筛选。模型对话导出到集中数据集，遵守现有 LLaMA-Factory/ShareGPT 规范。服务失败及未成功启动的实验不导出训练样本；模型 finish 自述不会覆盖原生终局判定。最终评分须与原生报告、layout 一致。

```bash
python -m pytest tests/test_pyrualean.py -q
```

测试覆盖真实迁入的 cells、IK、跨进程通信和 HTTP 消息循环，模型、SAM3 与物理环境采用明确替身，不等于真实模型/物理成功率验证。原分支验证记录留在 Git 历史。当前 Prompt 已精简为接口和任务协议，不再包含经验策略；旧结果不能转记为当前默认配置的成绩。
