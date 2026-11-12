# EMERGE 与 EmbodiedEvo

这两个预设通过通用 `openrsi agent` 入口运行，复用服务、工具、benchmark、记录和 UI。初始整合来自分支 `user/fyhong/emerge-embodiedevo-v02` 的 `7ddc2e3`，v0.3 继续补齐了原生协调、同场景 reset、经验对照和 UI；不表示完整复现两篇论文。当前用法见[简明 usage](emerge-embodied-evo-usage.zh-CN.md)，实际验收范围见[报告](validation/emerge-embodied-evo-v03-capabilities-20261108.md)。

## 实现范围

| 预设 | 当前流程 | 未实现 |
| --- | --- | --- |
| `emerge` | 可选原生 PLAN.md、恢复栈、执行前/中/后独立验证、工具按需读取与模式权限、现场事实整理；可委托真实 SAM3 与空间摘要 | 非阻塞并发专家、Cosmos/Robometer 候选择优链；RGB-D 替代 VGGT 时须明确记录 |
| `embodied_evo` | 持久程序和执行反馈 → 版本化 Skills/Lessons → 哈希冻结 → 新 Test 只读；RoboDojo 刚体 Playground 同场景 reset、独立额度；可显式加载校验过的完整练习记录作对照 | 非刚体场景的同场景 reset、原项目 Docker 编排与大规模迁移效果；跨模型测试需单独准备模型 B |

EMERGE 的 `max_recoveries` 限制连续未通过验证后的恢复机会；`unknown` 不算成功。verifier 不控制机器人。验证结果只是模型判断，任务是否成功仍由 benchmark 原生评分决定。

EmbodiedEvo 的 `python.execute` 保留变量和函数，提供 `get_instruction()`、`get_observation()`、`step(action)`、`reset()`。每次 `step` 最多执行一个原生控制步。RoboDojo 刚体 Playground 的 reset 恢复初始物理状态和本场景动作额度，保留 Python 变量，提交次数和总时间继续累计。其他环境尚未绑定可靠同场景恢复时明确报错；Test 始终禁止 reset。程序保留 `solution.py` 和每次提交版本，知识改写保留 `.versions`。详见[原生协调](emerge-orchestration.md)和 [UI 启动](ui-experiment-launch.md)。

## 启动

先安装 OpenRSI runtime 及对应 benchmark 的独立环境。示例使用标准 LIBERO spatial task 0、Codex `gpt-6-astra / xhigh`；可通过服务绑定替换模型与环境。

```bash
# 预览配置，不调用模型或仿真
python -m openrsi agent --config openrsi/config/emerge.example.json --dry-run
python -m openrsi agent --config openrsi/config/embodied_evo.example.json --dry-run

# 在包含 LIBERO 依赖的 Python 环境内运行
MUJOCO_GL=egl python -m openrsi agent --config openrsi/config/emerge.example.json
MUJOCO_GL=egl python -m openrsi agent --config openrsi/config/embodied_evo.example.json

# 另一个终端查看实时日志、图像和视频
python -m openrsi ui runs
```

标准 LIBERO 通过 `services.environment.settings.name: libero` 选择；`LIBERO_ROOT` 可指定外部源码根目录。安装完整的任务文件及资产，缺资产时使用对应 LIBERO 版本的官方安装工具。RLinf/LIBERO 的 `libero-download-assets --link /path/to/assets` 支持复用已有资产；不要修改 benchmark 源码。`libero_pro` 仍是独立的原有接口，二者不能用名称互换来宣称同一评测。

示例预算只用于有界试跑，并不保证完成任务。模型服务、VLA 权重、仿真资产需另行准备。

## EMERGE 调用 Pi0.5

上游 [VLAExecutor](https://github.com/EMERGE-Policy/EMERGE-Policy/blob/d6d0a2e2016ce363be8a9c5352c849a161291aef/robot/vla/mujoco_policy_executor.py) 已实现 `execute(instruction, step)`：从当前观测推理、只执行预测的前 `replan_steps` 步、重新观察，直到预算或终止条件满足。OpenRSI 用通用 `policy.run` 承载这条路径，复用已有 verifier，不引入独立策略运行框架。

```text
规划模型 → policy.run(policy="pi05", instruction=本轮子目标, max_steps=预算)
  → 当前图像和状态 + 子目标 → Pi0.5 → 执行动作前缀 → 重新观测/推理
  → 返回实际步数与停止原因 → verifier 检查 → 规划模型继续或修正指令
```

```bash
python -m openrsi launch --config openrsi/config/launch/emerge_policy_robodojo.yaml --dry-run
python -m openrsi launch --config openrsi/config/launch/emerge_policy_robodojo.yaml
```

[策略配置](../openrsi/config/experiments/emerge_policy_robodojo.yaml) 指定本地 RoboDojo Pi0.5、规划/验证两个模型角色及通用计划工具。`policies.pi05.replan_steps: 5` 控制每次推理后执行几步；`max_policy_steps` 限制一次委托的总步数。模型返回的 `max_steps` 不能超过此上限。调用前后 reset 策略，避免不同子目标共享预测缓存。

每次真实模型交互、策略推理、实际控制均沿用统一记录，并可生成指令条件化 LeRobot 数据。执行满预算、verifier 判断通过、benchmark 原生成功是不同信息。该配置验证 VLA 委托路径；不表示接通 Cosmos/Robometer 或完整复现上游并发专家与想象搜索。

## Playground 与 Test

运行前将 `code_session.knowledge_root` 和 `frozen_root` 改为本轮实验的明确路径；相对路径基于启动目录。默认不加载历史知识，也不随包提供学习好的 skill。

1. Playground 使用 `knowledge.write` 写入 `skills/` 或 `lessons/`。
2. `knowledge.freeze` 将这两类文本保存为带内容哈希的 `knowledge.json`；其他工作文件不转移，已有快照不能覆盖。
3. 修改 `embodied_evo.test.example.json` 的 `frozen_root` 指向该快照，选择新的 `knowledge_root`，另起一次 `openrsi agent`。
4. Test 从新机器人环境和新 Python namespace 开始。`knowledge.read` 返回已核验快照；不注册 write/freeze 工具。读取 Python helper 后，模型可以把代码交给下一次 `python.execute` 使用。

单次 agent 命令仍按上述配置连接；也可用 `openrsi campaign` 自动执行声明的多场景探索、冻结与 Test，见[研究流程](research-workflows.md)。原版使用固定 Playground，并在知识冻结后才采样 Test 场景；当前按配置跨场景运行的 Campaign 是通用扩展，尚未覆盖该完整协议。快照只冻结可转移知识，不包含模型上下文、Python 内存或仿真状态。

代码执行复用现有 `execution/code/kernel`，支持 NumPy、math 和既有允许模块。它不复制 EmbodiedEvo 原来的 NumPy facade/AST 检查器，因此不声称执行语法、内建函数或隔离方式与原项目完全一致。超时、取消或 worker 丢失会关闭该会话，不能默默丢弃状态后继续。

## 模型角色与文件中转

EMERGE 的 `agent.role` 与 `emerge.verifier_role` 可以绑定不同模型，也可以共用一个服务。两次真实调用分别按各自角色保存完整输入、输出、图像及可用 token 用量，统一进入 UI 和训练数据导出。

源分支的文件中转能力保留为 `file_relay` 服务适配器。模型运行机器启动：

```bash
python -m openrsi serve file-relay --config openrsi/config/file_relay.example.json
```

调用侧把模型服务设为：

```json
{
  "adapter": "file_relay",
  "settings": {
    "directory": "data/exchange/model",
    "timeout": 360,
    "max_requests": 16
  }
}
```

两侧通过共享目录交换请求；跨机器目录挂载或文件传送由部署环境提供。worker 使用正常模型适配器，认证保留在模型机器。每个传输会话的文件以 `call-000001` 顺序编号，响应关联检查、截止时间和原子写入避免串线。请求已经被 worker 接受但进程异常退出时，不自动重复提交模型调用；检查 `.claim` 文件和模型侧日志后再处理。原分支写死 `a800`、个人路径和专属端口的 SSH 脚本不随包提供。

中转目录是临时传输数据，不是训练集。运行记录仍按 LLM / Policy / Benchmark / Runtime 保存，训练集按 `recording.dataset_root` 集中归档；实际 provider 请求、回复和 token 证据由 worker 回传。没有公开模型交互证据时，不伪造训练样本。

## 本地验收（2026-11-05）

使用真实 Codex `gpt-6-astra / xhigh` 和标准 LIBERO spatial task 0：

| 检查 | 模型调用 | 实际控制步 | 结果 |
| --- | ---: | ---: | --- |
| EMERGE 规划 → 动作 → 独立验证 → 结束 | 3 | 1 | 两个角色分别保存交互 |
| Playground 跨轮代码 → 写 Skill/Lesson → 冻结 | 6 | 2 | 第二轮变量保留；生成两个知识文件 |
| 新 seed 的 Test → 读冻结知识 → 执行 helper | 3 | 1 | 未继承 Playground 变量；快照哈希保持一致 |

三次均为有界接口检查，未尝试完整完成任务，不计作任务成功。修复后的运行无模型、执行或记录错误；UI 能读取全部对话和图片，每条机器人轨迹提供 overview/wrist 合成预览，训练导出为集中保存的 ShareGPT 和 LeRobot v3 视频/动作数据。文件中转另外完成了一次真实模型请求，并返回原始响应和 token 用量。

首次真实运行发现 NumPy 状态无法写入代码反馈 JSON，已复用统一序列化工具修复，并加入带数组观测的端到端测试。全量回归：1098 passed、6 subtests passed。原始验证记录保存在本机 `runs/native-methods-integration-20261105/`，不加入源码或默认经验库。

## 任务轨迹验收（2026-11-05）

进一步使用同一 LIBERO spatial task 0、真实 `gpt-6-astra / xhigh`，以空任务记忆各执行一条轨迹：

| 方法 | 原生评分 | 控制步 | 模型调用 | 实际观察 |
| --- | --- | ---: | ---: | --- |
| EMERGE | 成功 | 134 | 18 次规划 + 17 次验证 | 抬升后一次 unknown，追加抬升/保持验证，再继续搬运 |
| EmbodiedEvo | 成功 | 182 | 18 次 | 多轮 Python 执行；前两次未确认抓稳，降低位置重抓后搬运 |

两条都在闭爪下放时触发原生成功并停止，没有追加松爪撤离验证。本次没有调用 VLA，EmbodiedEvo 没有生成或冻结知识，故只验证当前任务执行，不覆盖跨任务迁移效果。配置使用相同 seed，但未锁定官方缓存初始状态；单条轨迹不构成成功率评测。

测试补齐了 LIBERO 原生命令的公开 schema/示例，模型可直接从 `action_contract.native_command_schema` 获知 `{"value": [...]}` 格式；同时修复了 EmbodiedEvo 将环境终止误报为代码错误的问题。修复回归 34 项通过，另完成真实仿真单步终止检查。原始失败记录保留，没有覆盖为修复后的结果。

UI、ShareGPT 和 LeRobot v3 数据均完成核对。EMERGE 启动会话在评分和导出完成后返回 143，信号来源尚未确定；EmbodiedEvo 与独立终止检查正常退出。详细配置、视频和验收报告保存在本机 `runs/native-methods-task-evaluation-20261105-130703/report.md`，不随源码分发。

## 架构与许可

| 职责 | 位置 |
| --- | --- |
| 动作后验证与恢复流程 | `orchestration/workflows/verified_agent.py`；判断组件为 `evaluation/verification/subgoal.py` |
| Skill 文档读取、需求过滤与 workspace 覆盖 | `memory/knowledge/documents.py` |
| 通用操作说明 | `config/prompts/emerge/`，不包含任务轨迹或学习好的操作代码 |
| Skills/Lessons 冻结与校验 | `memory/knowledge/workspace.py` |
| 方法预设注册 | `orchestration/workflows/{emerge,embodied_evo}.py`，复用 AgentWorkflow |
| 代码会话与生命周期 | `execution/code/session.py`，复用 `execution/code/kernel` |
| 模型文件接口与 worker | `integrations/providers/file_relay.py`、`runtime/file_relay.py` |
| 标准 LIBERO | `integrations/benchmarks/libero_standard.py`，复用 benchmark codec 记录机制 |

EMERGE 移植部分保留上游 `docs/LICENSE` 的 Apache-2.0 文本及来源记录；其包元数据同时写 MIT，冲突明确记入 NOTICE。EmbodiedEvo 目前声明尚未选定项目许可证，因此**没有迁入源分支复制的 `embodied_evo_snippets.py` 与 `embodied_evo_worker.py`**，也没有复制它的提示、任务经验或知识库。迁入的是源分支自行编写的知识接口与 OpenRSI 装配，再复用本项目已有执行器。

详见 [来源与范围](../licenses/native-methods-integration.json)、[EMERGE NOTICE](../licenses/EMERGE-Policy-NOTICE.txt)。

## 通用架构补充

EMERGE 示例已增加 `planning`：模型可显式维护任务/恢复分支，每轮输入携带当前计划，状态保存到 episode 的 `method-state/plan.json`。可绑定预测与评分服务的 `plan.imagine` 是通用接口，未声称已接入官方 Cosmos/Robometer。EmbodiedEvo 的多场景流程示例为 `openrsi/config/embodied_evo.campaign.yaml`。本次新增验证是确定性架构集成测试，不替代上文真实任务轨迹，也不构成完整论文复现。

逐项功能、原版协议差异、公开源码依据与最小验证设计见[八方案功能验收矩阵](rsi-feature-validation-matrix.md)。

组件已按能力拆分：`SubgoalVerifier` 负责判断，`VerifiedAgentWorkflow` 负责验证时机与恢复规则，`WorkspaceKnowledge` 负责知识快照，`PersistentCodeSession` 负责代码执行；Playground/Test 权限配置位于通用 `code_session` 区块，装配映射位于 `execution/code/configuration.py`。配置中的参考方案名保留，旧Python入口不再提供。
