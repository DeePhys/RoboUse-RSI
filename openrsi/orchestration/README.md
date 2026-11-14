# Orchestration：工作流与 Agent 协作

本子系统组织任务决策、计划、监督接管、恢复和跨回合实验。算法与运行上下文放在同一职责目录中，但保持不同实现边界。

| 目录 | 职责 |
| --- | --- |
| `agents/` | 决策接口及实现；`runner.py` 组织输入、调用和工具反馈 |
| `planning/` | 当前计划栈、恢复分支与计划工具 |
| `workflows/` | 通用决策循环、代码对话、动作检查、窗口监督、探索和 Campaign 的调用顺序 |
| `assembly/` | 将配置装配为 Agent、记忆、检测与干预能力 |
| `recovery/planning/` | 恢复方案生成与校验 |
| `recovery/execution/` | 原生恢复回放、尝试和成对诊断流程 |
| `supervision/` | 并发监督、证据输入、接管与修复后交回；包括现有完整监督 Shell 驱动 |
| `campaign/` | 独立 Trial、探索尝试、阶段切换、冻结和独立测试 |

工作流通过 `core` 接口调用上下文；工作流本身不拥有网络、线程或仿真进程。运行上下文负责调用子系统、预算和资源，真实动作由 Execution 与 benchmark 适配完成。检测器给出结论，工作流决定是否升级、重试、接管或结束。

工作流由 `orchestration.registry` 注册；参考方法通过配置选择，也可接入自己的编排。阶段权限会转换为代码会话和知识存储的明确约束；测试期不能写入冻结知识。

[工作流与扩展接口](workflows/README.md) · [方法装配](../methods/README.md) · [Memory](../memory/README.md) · [Execution](../execution/README.md)

## 使用入口

从项目根目录运行 `python -m openrsi methods run emerge_policy --dry-run`，查看角色和工作流的装配结果。实际运行前按 [方法说明](../methods/emerge_policy/README.md) 配置模型服务和环境。需要自定义流程时，从 [方法模板](../methods/example/README.md) 选择已有工作流，再按接口扩展必要的操作。
