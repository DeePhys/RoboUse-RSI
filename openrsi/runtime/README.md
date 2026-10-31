# runtime：任务编排与执行

runtime 负责让各模块组成一条运行中的任务：决定何时请求模型、执行工具、检测、干预、写入记忆及停止。RPC 的连接与协议由 services 负责。

| 代码组 | 职责 |
| --- | --- |
| `agent_loop.py`、`capability_execution.py` | 执行 Agent 的工具调用；真实控制步计数、取消、反馈与有界 policy 委托 |
| `episode.py`、`supervisor.py` | 原生 episode 与检测/干预调度 |
| `icl/` | ICL 对话、观测归档、真实执行反馈、调用预算与用量结算 |
| `icl_rollout.py`、`policy_rollout.py`、`candidate_loop.py`、`service_rollout.py` | 对应执行协议的循环与结束条件 |
| `hosts/` | 将 benchmark、模型服务、原语、预算和结果保存组装成可运行环境服务 |
| `launch/`、`icl_run.py`、`agent_run.py` | 加载配置，启动工作流或模型，管理所属进程 |
| `recovery/`、`supervision/`、`supervised_rollout.py` | 监督窗口、恢复分支与实际干预执行 |
| `datasets/`、`evaluation/`、`validation/`、`replay_icl.py` | 数据准备、评测调度、启动预检与记录重放 |
| `screening.py`、`policy_failure.py`、`evidence.py` | 筛查/反馈/原语执行连接与运行记录 |

典型调用链：

```text
CLI → config → runtime.launch
                    ↓
       runtime 循环 → agent / detection / intervention
                    ↓
       tools 能力契约 → runtime 执行绑定
                    ↓
       services 传输 / robot 模型适配 / benchmark 控制
                    ↓
       观测与真实回执 → memory → context → 下一轮决策
```

`launch/policy.py` 支持原生模型和 ICL 工作流；`launch/model_servers.py` 负责厂商协议服务的模型初始化、预热和清理。
`icl/requests.py` 与 `icl/planner.py` 持有运行预算；`services.responses_http` 不读写运行记忆或预算。

ICL 默认 full 记忆，也可选 anchored；这里没有单列论文专用算法。现有 ICL 观测和动作协议仍适配 RoboDojo，不能仅更换 benchmark 名称就宣称支持其他机器人。
旧 `robot/models/icl/` 和 `services/icl_policy.py` 源码入口已删除，CLI 的 `serve icl`、`serve policy`、`serve pi05`、`serve robotwin-policy` 用法保留。

执行中只记录真实发生的步数；单步拆分保留动作说明。关闭模型或子进程由创建它的组装层负责。runtime 不导入 cli。
