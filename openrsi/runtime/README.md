# Runtime：执行与资源管理

Runtime 把方法、组件和外部接口装配为可运行任务，负责执行权限、预算、取消、线程、资源释放和真实反馈记录。通用 Agent、动作策略 episode、窗口监督与探索外循环的操作顺序由 `methods` 决定。

| 代码组 | 职责 |
| --- | --- |
| `agent_loop.py`、`capability_execution.py` | 决策/工具执行上下文，调用去重、预算、取消、真实控制步与回执校验 |
| [supervised_rollout.py](supervised_rollout.py) | 窗口执行上下文，单个在途筛查、主线程修复、执行记忆、结果保存 |
| `exploration.py`、`policy_skill.py`、`memory_corpus.py` | 外层尝试/提炼/发布、VLA skill 执行、经验快照与相对计划产物 |
| `services/` | 服务生命周期、角色路由、会话独占、本地对象绑定；具体连接在 integrations |
| `hosts/` | 将 benchmark、原语、模型与预算装配成可运行服务 |
| `launch/`、`icl_run.py`、`agent_run.py` | 配置装配、预检、所属进程启动与关闭 |
| `icl/` | RoboDojo ICL 协议的观测归档、记忆/上下文装配、真实执行反馈与调用用量结算 |
| [episode.py](episode.py) | 动作策略执行上下文；方法决定前后检查与干预顺序，Runtime 保留重规划预算和交互记录 |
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

现有 RoboDojo ICL 和成对监督驱动保留其输入输出与评测语义；它们还不是任意 benchmark 通用的流程上下文。`exploration` 已提供多次尝试、经验提炼和发布上下文；多任务迁移和自动效果评测尚未完成。

CLI 的 `agent`、`icl`、`serve`、`supervise` 等命令继续可用。共享模型服务可以绑定多个功能角色。仿真只在拥有它的线程上执行，后台审查只接收已构造的观测证据；工具执行写入真实步数，不把请求步数当成已执行步数。

详见 [Methods](../methods/README.md)、[Services](services/README.md)、[RoboDojo 监督运行](supervision/NATIVE.md)。

`AgentRunner` 的调用方负责准备/重置环境；`EpisodeRunner.run()` 通过 codec 重置环境和本轮记忆；原生窗口监督由宿主初始化环境后运行。不要把这三种启动契约混用。

## 实验记录

新运行按 LLM、Policy、Benchmark、Runtime 四类保存交互：一次调用一个格式化 JSON，原子更新输入输出，不重复生成 JSONL 或阅读副本；二进制附件去重，任务评分与运行状态分开。目录、保存级别、读取与扩展见 [实验记录格式](RECORDING.md)。
