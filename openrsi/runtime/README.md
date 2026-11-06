# Runtime：执行与资源管理

Runtime 把方法、组件和外部接口装配为可运行任务，负责执行权限、预算、取消、线程、资源释放和真实反馈记录。通用 Agent、动作策略 episode、窗口监督与探索外循环的操作顺序由 `methods` 决定。

| 代码组 | 职责 |
| --- | --- |
| `campaign.py`、`campaign_knowledge.py`、`knowledge.py`、`planning.py` | 独立 Trial 生命周期、知识协议绑定/冻结校验、计划状态保存及想象服务路由 |
| `agent_loop.py`、`capability_execution.py` | 决策/工具执行上下文，调用去重、预算、取消、真实控制步与回执校验 |
| [supervised_rollout.py](supervised_rollout.py) | 窗口执行上下文，单个在途筛查、主线程修复、执行记忆、结果保存 |
| `exploration.py`、`policy_skill.py`、`memory_corpus.py` | 外层尝试/提炼/发布、VLA skill 执行、经验快照与相对计划产物 |
| `assembly/` | 将配置构建为 context、memory、monitor、intervention 和 Agent policy；配置层只加载与校验 |
| `code_execution/` | Python 工具执行、程序与 cell 防护、模型重试、deadline 与工具反馈 |
| `recording/` | 交互和附件写入、顺序命名；finalize 协调媒体与训练数据产出 |
| `services/` | 服务生命周期、角色路由、会话独占、本地对象绑定；具体连接在 integrations |
| `native_policy/controller.py`、`robot_cells/`、`cell_kernel/` | 共享仿真/策略进程生命周期、通用机器人工具装配、隔离 Python cells；流程由 `methods/workflows/robot_cells.py` 决定 |
| `hosts/` | 将 benchmark、原语、模型与预算装配成可运行服务 |
| `launch/`、`icl_run.py`、`agent_run.py` | 配置装配、预检、所属进程启动与关闭 |
| `run_paths.py` | 实验运行目录分配、同秒并发防覆盖；名称字段由 `config/experiment.py` 校验与生成 |
| `icl/` | RoboDojo ICL 协议的观测归档、记忆/上下文装配、真实执行反馈与调用用量结算 |
| [episode.py](episode.py) | 动作策略执行上下文；方法决定前后检查与干预顺序，Runtime 保留重规划预算和交互记录 |
| `robodojo_evaluation.py` | 为 RoboDojo 实例绑定执行回调，保留原生评分，处理策略失败记录及可选中断评分标记 |
| 各 `*_rollout.py`、`candidate_loop.py` | 不同原生执行协议的适配、步进和终止判断 |
| `recovery/`、`supervision/` | 现有恢复分支、回放与成对监督实验驱动 |
| `datasets/`、`evaluation/`、`validation/` | 数据准备、评测执行、运行前检查 |

## Runtime 如何执行方法

Runner 调用 `workflow.run(self)`，自身实现方法所需的上下文协议：

| 执行器 | 方法使用的操作 | Runtime 保留的职责 |
| --- | --- | --- |
| `AgentRunner` | `decide / execute / finish` | 观测与记忆装配、当前决定校验、工具执行与记忆写入 |
| `EpisodeRunner` | `propose / check / intervene / execute / record` | 策略调用、重规划预算、动作回执与交互记录 |
| `WindowSupervisor` | `window / start_screen / await_screen / expert` | 仿真主线程执行、一个在途筛查、专家修复与验证状态 |
| `ExplorationRunner` | `attempt / reflect / publish / finish` | 重置并装配内部 Agent、读取真实评分、保存及验证经验产物 |

方法决定调用顺序；取消、预算和执行校验仍在这些操作内部。方法参数中的 `context` 是 Runner 提供的接口，不是模型消息或服务会话。接口定义见 [workflows.py](../core/workflows.py)、[exploration.py](../core/exploration.py)。

## 扩展边界

两条扩展路径：

- 新增算法：实现 `components` 对应协议，由 Runtime 注入。
- 更换流程：实现 `methods` 工作流，调用 `core/workflows.py` 或 `core/exploration.py` 的接口，复用现有执行器。

如果所需操作还不存在，应先扩展协议与对应 Runtime。例如 Agent 的 `execute()` 把工具执行和记忆写入封装在一起，当前也没有后台监督操作；方法不能通过重新排列已有调用凭空获得这些能力。

现有 RoboDojo ICL 和成对监督驱动保留其输入输出与评测语义；它们还不是任意 benchmark 通用的流程上下文。`exploration` 已提供多次尝试、经验提炼和发布上下文；`campaign.py` 已能跨配置场景运行、冻结知识并汇总独立测试结果；方法专用的场景协议与迁移效果对照仍未完成，例如 EmbodiedEvo 的同场景 reset、冻结后 Test 采样和恢复。

CLI 的 `agent`、`icl`、`serve`、`supervise` 等命令继续可用。共享模型服务可以绑定多个功能角色。仿真只在拥有它的线程上执行，后台审查只接收已构造的观测证据；工具执行写入真实步数，不把请求步数当成已执行步数。

详见 [Methods](../methods/README.md)、[Services](services/README.md)、[RoboDojo 监督运行](supervision/NATIVE.md)。

`AgentRunner` 的调用方负责准备/重置环境；`EpisodeRunner.run()` 通过 codec 重置环境和本轮记忆；原生窗口监督由宿主初始化环境后运行。不要把这三种启动契约混用。

## 实验记录

日志按运行留在 `runs/`，训练数据统一发布到可独立搬迁的 `data/datasets/default/`，集合索引支持跨实验选取。默认同时保存 [LLaMA-Factory 多模态样本与 LeRobot 数据集](DATASETS.md)、JSON 交互及多模态附件。四类交互文件持续用于实时查看、回看与追踪，结束后仍保留；训练样本通过路径或事件序号关联原记录。[运行记录细节](RECORDING.md)。

实验分组、运行目录和命名覆盖方式见[实验命名](NAMING.md)。

`assembly/policies.py` 为 Agent 和 Python cells 共用策略绑定与观测编码；`native_policy/policy.py` 把 cells 的 `pi0_pick` 接到统一 `policy_skill` 执行器，仿真仍由主线程通过 bridge 执行。

EMERGE / EmbodiedEvo 使用既有 `agent_run` 装配与记录；`code_session.py` 将代码原语交回拥有仿真的线程，并复用 `cell_kernel` 的持久进程。`file_relay.py` 负责共享目录的模型 worker 调度，模型协议仍由 integrations 提供。见 [接入说明](../../docs/emerge-embodied-evo.md)。

跨场景运行与输出约定见[研究流程](../../docs/research-workflows.md)。执行器扩展契约位于 `core/campaign.py`，新流程不应直接调用第三方方法宿主。

通用 `PersistentCodeSession` 执行持久代码，`SessionAgent` 保证退出时关闭资源。阶段规则由方法层转换为明确权限；运行器仅负责执行约束。`AgentRunner.decide(prepare=...)` 在当前计划/观测装配后执行方法准备逻辑，准备期间取消或环境结束后不会继续调用规划模型。

原生代码策略共享 `core/execution.py` 的 `additional_info.execution` 状态与等待协议；两种代码执行器直接消费同一观测，不再互换方法专属字段。

代码对话的调用顺序由 `CodeDialogueWorkflow` 决定，依赖 `core.workflows.CodeDialogueContext`。`runtime/code_execution/dialogue.py` 提供其执行接口，`integrations/providers/code_protocol.py` 编码模型请求。工具契约留在 `components/tools/python_cells/cells.py`。

`CampaignRunner` 为实际启动的每次 trial 写入 `trial-result.json`，异常时记录 `status`、异常类型与原因，`success: null` 表示未取得可靠评分。父 `campaign.json` 保留相同结果；汇总分别统计 `scored` 与 `unscored`。
