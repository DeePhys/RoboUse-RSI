# 通用机器人代码控制（HexaShell 参考预设）

`openrsi hexashell` 默认运行新版 **Python cells + 通用机器人工具**：LLM 写一段 Python，工具执行并返回结果，LLM 根据结果和图片继续决策。Python 变量跨轮保留，机器人动作由 OpenRSI 仿真主线程执行。

参考版本固定为 [HexaShell e0190dd](https://github.com/HexaFuture/HexaShell/tree/e0190ddb757955131578e9f9071f4ee8e7113f7a)。算法已拆入 OpenRSI，不运行 HexaShell 子模块，不修改第三方 benchmark；模型权重、机器人几何资产、任务 skill 和实验记录均不打包进源码。

## 快速运行

先按 [环境指南](../environment/README.md) 准备 RoboDojo、兼容的 Isaac Sim 和独立策略 Python 环境。策略环境需安装官方 SAM3 及其权重；已有配置可参考 [PyRUA-Lean](pyrualean.md)。

```bash
python -m pip install -e '.[runtime,hexashell]'
.venvs/reference-policy/bin/python -m pip install -e '.[hexashell]'

# 单独下载机械臂 URDF 与机器人遮挡模型，约 0.5 MB；默认不使用代理
python -m openrsi assets download \
  --manifest openrsi/config/assets/robodojo_robot_geometry.json \
  --destination data/robot_models/robodojo-x5 \
  --receipt data/robot_models/robodojo-x5/download.json

python -m openrsi hexashell --task general_pickup --dry-run
python -m openrsi hexashell --task general_pickup --check
python -m openrsi hexashell --task general_pickup --seed 0 --layout 0
```

修改 [robot_cells.example.json](../openrsi/config/robot_cells.example.json) 中的策略解释器、SAM3 权重和模型参数，或通过 `--config` 选择自己的 JSON/YAML。路径相对配置文件解析；`skill_file / score_file` 使用显式绝对路径。`--sim-python / --data-root` 选择仿真环境和资产。`--max-steps` 可以收紧动作预算，`--capture-only` 仅采集初始观测。

默认模型通道为本机已登录的 Codex，`reasoning_effort: xhigh`。也可以选择：

| 模型通道 | 配置 |
| --- | --- |
| Codex 登录服务 | `model_transport: codex`，模型只生成工具参数，执行权留在 OpenRSI |
| OpenAI-compatible Chat Completions | `model_transport: http`、`api: openai`、`base_url`、`api_key_env` |
| Anthropic Messages | `model_transport: http`、`api: anthropic`、`stream: true`、对应模型和端点 |

密钥只放环境变量。`sam3_url` 可指向兼容的 SAM3 候选分割服务；未配置时使用本地权重。Codex 与 HTTP 是不同的模型传输方式，不能将它们的输出当作完全相同的实验条件。

## 一轮发生什么

```text
任务指令 + 初始机器人状态/三视图 + 工具说明 + 可选 skill
  → LLM 返回 python(code)
  → 独立 Python cell 调用 robot.*
  → 感知/运动算法 → 原生关节控制 → 新观测
  → cell 输出、异常和 look 图片加入上下文
  → 图像窗口裁剪 → 下一轮 LLM
```

LLM 只有两个顶层工具：`python` 和 `finish`。`finish` 停止尝试，成功与否始终由 benchmark 判定。一次 cell 可以包含多个机器人调用，因此一次模型回复、一次 cell 和一个仿真步不是同一概念。

| 机器人接口 | 用途 |
| --- | --- |
| `goto / gripper / home / wait` | 末端运动、夹爪、回位、等待；最终执行原生关节动作 |
| `find` | 文本、点或框提示分割，可返回多个候选 |
| `measure` | 多视角轮廓匹配、机器人遮挡剔除、三维尺寸/高度/方向估计与对象跟踪 |
| `to_world / to_pixel` | 像素与世界坐标转换、表面点和双视图几何 |
| `look / image / camera` | 带标记、分割轮廓、网格、裁剪或拼图的图片，以及相机参数 |
| `task / state / things` | 当前任务、本体状态、已测量对象；`task / things` 是属性 |

`goto(dry_run=True)` 只检查可达性和路径，不执行动作。运动可能返回接触/净空提示；无法执行、运动受阻、抓持掉落分别通过 `NotExecuted / Blocked / Dropped` 中断当前 cell，防止后续动作从错误状态继续。LLM 会收到异常并可重新观察和调整。`contact / gentle` 与 `motion: v1/v2/v3` 提供不同运动设置。

## 上下文和 skill

初始三张图固定保留，文字、工具调用及工具结果保留。默认图片超过 20 张或 10 MB 时，移除最早的非固定图片，降至 14 张及字节低水位；原位置换成文字占位符。图片变更后，受影响的 Anthropic 历史签名 thinking 块也会移除。实际限制以配置为准；固定图片不会为了满足上限而被删除。

`skill_file` 是用户显式选择的任务经验，`score_file` 是显式提供的公开评分说明。两者均记录来源路径和 SHA-256；默认不读取历史 runs、不自动匹配任务名、不加载上游 skill。可以用已有实验记录总结草稿，经用户审核后再在下一次实验中选择。**当前未实现自动 skill 生成、筛选和发布循环。**

## 代码位置与扩展

| 层 | 实现 |
| --- | --- |
| 流程算法 | `orchestration/workflows/robot_cells.py`；`cell_method` 选择流程，默认 `robot_cells` |
| 通用工具接口与结果 | `execution/tools/robot_cells.py`、`core/robot_results.py` |
| 运动算法 | `robotics/motion/pose_control/` |
| 多视角感知 | `robotics/perception/multiview/` |
| 图像窗口记忆 | `memory/context/image_window.py` |
| 模型与隔离接口 | `integrations/models/sam3_multi.py`、`providers/cell_gateway.py`、`isolation/python_cells.py` |
| 执行装配 | `execution/code/cells/`、`execution/code/kernel/` |
| 共享仿真进程生命周期 | `execution/code/native/controller.py`；外层 `method: native_policy` |

新增流程可注册自己的 `cell_method`，复用模型、工具、仿真和记录接口；替换分割服务不需要改流程。当前此预设的物理标定和端到端适配针对 **RoboDojo ARX X5**。OpenRSI 支持其他 benchmark，并不代表此预设已在它们上验收；上游 RoboCasa、LIBERO、RoboTwin、URAI 专用适配尚未迁入。

## 日志、UI 与训练数据

沿用 [统一记录与 UI](experiment-recording-and-ui-brief.md)：按 `llm / policy / benchmark / runtime` 分类。每次实际模型请求和响应、用量、Python 输出和工具反馈都会记录；图片进入附件，机器人三视图与原生动作经共享 recorder 保存。结束后，符合条件的模型交互和机器人数据分别进入 LLaMA-Factory 和 LeRobot 数据集，不另建 HexaShell transcript。

与旧 Shell 会话不同，新版由 OpenRSI 显式构造每一轮输入，能够记录实际提交给 Codex/HTTP 的公开请求和返回。UI 在执行过程中展示模型轮次、工具反馈及机器人观测。模型或感知服务异常不会被当作成功实验；动作拒绝没有产生的控制步不会伪造进机器人训练数据。

## Shell agent：另一种执行方式

Shell agent 与 Python cells 都保留为独立执行方式。前者来自较早的 HexaShell 实现，但保留它的原因是执行范式不同，不是兼容历史配置。

| 对比 | Shell agent | Python cells |
| --- | --- | --- |
| 模型会话与工具循环 | 由外部 coding agent 管理，OpenRSI 接收 `robo` 命令 | OpenRSI 构造每轮输入、调用模型、执行 cell 并回填结果 |
| 模型工作空间 | 隔离的 shell、脚本和文件；也能编写 Python | 持续 Python namespace，变量、对象和函数跨 cell 保留 |
| 机器人调用 | 命令行参数与结果文件 | `robot.*` 函数、结构化返回对象与异常 |
| 上下文与记录 | 当前 Codex Shell 只暴露公开会话事件，内部完整请求不可见 | 实际公开模型请求、响应及图像窗口由 OpenRSI 管理 |
| 研究用途 | coding agent 自主编程、文件工作流、命令工具组合 | 可控 ICL/memory、逐轮对话数据、代码执行与反馈策略 |

两者当前的工具实现也不同：新版多视角感知、对象跟踪和运动反馈不自动出现在 Shell 模式中。这是工具组件的差异，不是 Shell 语言的能力限制。后续可以共享工具实现，同时保留两种流程；比较流程时应固定模型、工具、提示与预算，避免把其他差异当作流程效果。

运行 Shell agent：

```bash
python -m openrsi hexashell --mode shell \
  --config openrsi/config/hexashell.example.json --task general_pickup
```

旧流程注册名为 `shell_commands`，使用 Codex CLI 和 bubblewrap。默认仅九个通用命令。任务 recipe 仍只能通过 `assets task-pack robodojo-shell` 显式下载并选择，见[经验边界](experience-boundary.md)。其内部逐轮输入不可见，公开 Shell 会话记录不冒充完整训练对话。

## 验证与许可证

```bash
python -m pytest tests/robot_cells tests/test_pyrualean.py \
  tests/test_hexashell_adapter.py tests/test_hexashell_workflow.py -q
```

已在 RoboDojo `general_pickup` seed 0 / layout 0 上用 Codex xhigh + 本地 SAM3 完成真实验证：4 轮模型调用、44 个原生控制步，原生评分 1.0；未加载 skill 或评分文件。统一导出得到 4 条 VLM 样本和 44 帧 LeRobot v3 数据，每个相机视频均为 44 帧。此结果是单任务闭环验收，不代表官方全任务成绩或其他模型通道的真实服务验收。

测试覆盖动作拒绝、受阻/掉落、几何测量、对象抓持跟踪、沙箱、流式协议和图像历史。没有下载几何资产时，相关几何测试会显式跳过。替身测试验证接口和算法约束，不能替代真实物理任务成绩。

Apache-2.0 原文、上游 NOTICE、修改范围和文件映射保存在 [licenses](../licenses/HexaShell-NOTICE.txt)。外置机器人几何来自 RoboDojo，遵守 [MIT 许可证](../licenses/RoboDojo-MIT.txt)。本次未复制任务解法、历史 skill、评分表、模型或 benchmark 资产。

## 动作参数

Shell预设的内置工具从配置 `motion` 读取 `joint_speed`、`joint_acceleration`、`settle_tolerance`、`settle_max_steps` 和 `gripper_steps`；默认分别为5、10、0.01、10和8。配置按实例注入，不再读取 `HEXASHELL_*` 环境变量。显式外置工具包包含固定步数/时序假设，使用它们时只允许默认motion设置，避免自定义参数与工具预算不一致。该配置不改变Python cells预设的运动接口。
