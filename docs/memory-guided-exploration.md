# 记忆驱动的规划与探索

OpenRSI 将 RPent 的主要机制拆为可组合组件：LLM 读取经验、选择感知/动作/VLA 工具；执行器记录真实反馈；外层流程决定何时重试、提炼和发布经验。运行时不导入 RPent，也不通过它启动实验。

参考版本固定为 [RLinf/RPent `0e406bb`](https://github.com/RLinf/RPent/tree/0e406bb96d670d0c18a4cea9a6ea047119661d19)。文件指纹见 [reference manifest](../openrsi/config/references/rpent.json)，移植代码保留 [Apache 2.0 许可与修改说明](../licenses/RPent-NOTICE.txt)。**目前是方法机制接入与 RoboDojo 流程验证，不是官方成功率的等价复现。**

## 模块分工

| 机制 | OpenRSI 实现 | 可替换内容 |
| --- | --- | --- |
| LLM 读记忆、选工具、观察反馈 | `components/agent` + `methods/workflows/agent.py` | 决策模型、提示、工具集合、上下文策略 |
| 抓取策略及提前返回 | `runtime/policy_skill.py` + `components/actions/grasp_stop.py` | VLA、终止规则参数、按动作或 chunk 检查 |
| 三层文件经验 | `components/memory/protocols/layered_files.py` | 外部文档协议与内部 MemoryEntry 转换 |
| 权限、合并、快照 | `components/memory/management/corpus.py` | 发布规则、冲突处理与证据累计 |
| 经验提炼 | `components/memory/memory_in/distillation.py` | 提炼模型、提示、协议 |
| 多次尝试与发布顺序 | `methods/workflows/exploration.py` | 尝试预算、终止条件、提炼/发布时机 |
| 环境重置、服务复用、真实评分与日志 | `runtime/exploration.py` | 注入其他 workflow，继续复用资源管理 |
| 定位、IK、夹爪、稳定与放置 | `integrations/benchmarks/control/dual_arm_*`、`position_ik.py` | benchmark 对应的控制适配 |
| 文本分割与中心点 | `integrations/models/segmentation.py` + `components/perception/mask_anchor.py` | 独立 SAM3 服务；需额外安装和权重 |
| 相对动作配方生成与重放 | `components/memory/memory_in/grounded_plan.py`、`components/agent/grounded_plan.py` | 感知服务、相对偏移与重试预算 |

`services/bindings` 继续负责“连接哪个服务、谁承担哪个角色”。规划与经验提炼可以绑定同一个模型，也可以分别配置。原语和 VLA 在仿真所属线程执行，后台模型不会直接控制仿真。

## 运行 RoboDojo

**推荐使用参考模型的新入口：[原生工具会话安装与运行](native-tool-setup.md)。** 它使用指定的 Pi0.5 `59999`、SAM3、Codex SDK 持久会话和 steppable benchmark runtime，已完成抓取、经验发布、LLM 回读和无 LLM 重放，见 [验证记录](native-tool-validation-20261102.md)。

下面的 `memory_guided_exploration.yaml` 是较早的 structured provider 简化示例，保留用于接口调试；它使用不同权重和预算，不能作为参考模型配置。

先准备 RoboDojo 仿真、任务资产、匹配 ARX-X5 的 Pi0.5 权重，以及本机 Codex 登录。当前本机示例使用 `.venvs/robodojo-cloth` 的 Isaac Sim 5.1 环境和独立 `.venvs/pi05` 策略环境；安装方法见 [环境指南](../environment/README.md)。不会自动下载模型或接受许可。

1. 修改 [实验配置](../openrsi/config/experiments/memory_guided_exploration.yaml) 中的权重、解释器、模型、记忆目录和预算。此文件是 `run + method` 的外层流程配置，不是 `launch` 配方。
2. 准备经验目录。已有经验可无损导入；从零开始则创建索引：

```bash
mkdir -p data/memory/robodojo-local
printf '# Memory\n\nNo published experience yet.\n' > data/memory/robodojo-local/MEMORY.md
```

3. 检查配置并预览启动命令：

```bash
python -m openrsi explore \
  --config openrsi/config/experiments/memory_guided_exploration.yaml \
  --output runs/memory-guided/preview --dry-run
python -m openrsi launch \
  --config openrsi/config/launch/memory_guided_robodojo.yaml --dry-run
```

4. 使用已配置好许可状态的环境启动：

```bash
python -m openrsi launch \
  --config openrsi/config/launch/memory_guided_robodojo.yaml
```

`attached_benchmark` 只能由 RoboDojo 宿主装配，所以该例实际运行使用 `launch → serve robodojo --rollout agent`。通用 `explore` 可以直接执行其他已注册、能独立启动的环境服务。RoboDojo 宿主将实验配置中的本地路径相对项目根目录解释，避免仿真切换工作目录后找不到文件。

当前例子是 `general_pickup`、seed/layout 0、最多 100 个物理控制步，LLM 使用 xhigh，Pi0.5 每次预测 10 步。它未开启 SAM3，不用于验证分割或冻结配方重放。`pi0_pick` 允许多次 chunk，并在检测到抓取时立即丢弃本 chunk 剩余动作，把控制权还给 LLM。

## 一轮内与轮次之间

```text
外层 exploration
  ├─ reset benchmark，创建新的当前轨迹 memory
  ├─ 内层 agent
  │    ├─ 读 memory/MEMORY.md 和相关文档
  │    ├─ 看观测 → 选择原语或 pi0_pick → 执行 → 写 MemoryUnit
  │    └─ 到达环境终止、决策预算或 agent finish
  ├─ 读取 benchmark.result（LLM 无权声明成功）
  ├─ distiller 从实际交互提炼经验 → 本轮 inbox
  ├─ 合并经验；仅成功轨迹发布 audit + recipe
  └─ 若需重试：同一组服务，新环境状态、新轨迹 memory、更新后的经验库
```

外层 `attempts`、`stop_on_success`、`reflect`、`publish` 均可配置。自定义 `context_kind = "exploration"` 工作流，可通过 `attempt / reflect / publish / finish` 改变流程；框架仍校验尝试归属和实际评分。默认外循环不保留模型的原生 SDK 会话，每轮从已发布的经验重新开始。

RPent 当前 RoboDojo 入口只支持单次评测；把探索外循环用于 RoboDojo 是本项目扩展。正式对照实验应使用同一环境、模型、提示、工具、动作预算和冻结经验库，并明确这个差异。

## 两种 memory

**当前轨迹**仍使用 OpenRSI 的 MemoryUnit，保存调用、反馈、前后观测引用、真实步数与子执行轨迹。`full / anchored / recent` 只改变送给 LLM 的历史选择，不删除底层记录。`recent.count` 数的是完整工具交互，不是物理动作，也不是上游 API 消息数；它不等价于 RPent 的原生 sliding-window compaction。

**跨轮经验**保存在文件库中：

```text
MEMORY.md                      # 全局/任务类经验索引
 global/*.md                   # 通用操作、感知、失败经验
 task-family/*.md              # 任务类经验
 task-specific/<cell>.json     # 成功轨迹的审计
 task-specific/<cell>_recipe.jsonl
 task-specific/arrays/*        # 配方引用的无损图像/数组
 _internal/inbox/<cell>/*.md    # 当前探索尝试的草稿
 _internal/merged/<cell>/*      # 已处理草稿
 _internal/conflicts/*         # 与旧正文冲突的新正文
 flash/*                       # 可选冻结计划
```

LLM 按需调用 `read_text_file`、`list_dir`，不会默认把所有文件拼进 prompt。评测禁止写经验库；探索只允许写自己的 inbox。两种模式均可写本轮 `output/`，没有任意文件系统访问权限。每次读取记录路径和内容哈希。运行日志中的相机图像按内容去重，保存在 `arrays/` 的 PNG 文件中；JSON 只记录引用，避免把像素展开成巨大的数值列表。

发布沿用参考的证据合并规则：已有正文保持不变、增加证据 cell，冲突正文另存；达到多个 cell/任务的条件会升级 confidence。这里的 confidence 是参考方法的记账规则，不是经过统计校准的正确率。无足够证据时允许提炼结果为空，失败经验可发布，但失败动作配方不会进入成功任务库。

外部 Markdown、JSON 和 recipe 可原样导入，字节指纹不变。OpenRSI **新生成**的 recipe 使用自己的 MemoryUnit JSONL；它不是 RPent recorder 的原始 JSONL，两者不能直接交换重放入口。

```bash
# 复制已下载的经验库到一个新目录，不改原文件
python -m openrsi memory corpus import --root /path/to/corpus --output data/memory/frozen
# 生成并保存内容快照
python -m openrsi memory corpus snapshot --root data/memory/frozen --output runs/memory-snapshot.json
```

只读评测：取实验配置的 `run` 内容作为 Agent 配置，将 `experience.mode` 改为 `evaluate`；可把快照 JSON 对象填入 `experience.snapshot`。继续通过 `serve robodojo --rollout agent --agent-config ...` 启动。评测前后会验证经验库未改变。

## 感知与冻结计划

在 Agent 配置中增加独立感知服务和角色：

```yaml
services:
  segmenter:
    adapter: sam3
    settings:
      checkpoint: /path/to/sam3.pt
      device: cuda
bindings:
  perception:
    service: segmenter
    operation: segment
perception:
  role: perception
  cameras:
    cam_head: overview
    cam_left_wrist: left_hand
    cam_right_wrist: right_hand
```

这是追加片段，需要合并到已有 `services/bindings`，并将 `segment` 加入 `agent.policy.allowed_tools`。SAM3 依赖和 checkpoint 由用户环境提供；当前接入文本分割，尚不支持上游点提示工具。

真实轨迹必须记录 `segment → mask centroid → back_project → action`，且每次运动后重新定位，才可导出：

```bash
python -m openrsi memory freeze --run /path/to/attempt \
  --task general_pickup --output runs/frozen-plan.json
```

将返回的完整计划对象放入 Agent 配置的 `replay.plan`，`replay.task` 设为匹配任务，可使用相同执行器重放。重放前预检目标，每次移动重新定位，使用“当前目标坐标 + 记录偏移”，而非重复旧的绝对坐标。定位缺失、偏移过大或工具失败会中止。抓取启发式、目标邻近检查与可选腕部复核都不读取 benchmark 评分。没有真实分割证据的轨迹会拒绝导出，不会伪造锚点。

## 复现边界

| 项目 | 状态 |
| --- | --- |
| 分层经验读写、证据合并、成功配方发布 | 已实现；跨两轮行为测试覆盖复用与失败隔离 |
| VLA 抓取提前停止 | 已实现；RoboDojo 按每动作检查，LIBERO 参数/检查频率可表达，后者未实跑 |
| RoboDojo 深度反投影、位置 IK 与运动原语 | 已移植到自有适配层；部分数值行为与固定上游函数输出对照 |
| SAM3 文本分割、相对计划生成与重放 | 真模型与冻结抓取计划已实跑成功；带偏移运动、复核和重试仍需更多真实任务覆盖 |
| Codex/API/Claude 原生 planner 会话 | Codex SDK + MCP 持久会话已实跑；压缩由 SDK 管理；API/Claude 原生会话尚未接入 |
| 官方发布经验库、官方模型与预算的配对评测 | 已采用指定 RoboDojo Pi0.5 与 SAM3；使用本地新建经验库，未进行官方配对统计评测 |
| LIBERO、RoboCasa、RoboTwin 上的同方法结果 | 尚未验证；已有其他 benchmark 接口不等于已完成该方法适配 |
| 官方效果/成功率复现 | 尚不能宣称；需补齐以上条件并多任务、多种子对照 |

最新 RoboDojo 记录见 [参考模型完整流程验证](native-tool-validation-20261102.md)，早期简化运行见 [历史报告](memory-guided-validation-20261102.md)。进一步优化时，应保存参考配置与经验快照，在单独配置中替换检索、提炼、skill 停止条件或外层调度，避免把方法改进和基础迁移的差异混在同一结果里。
