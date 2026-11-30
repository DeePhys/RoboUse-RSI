# EMERGE-Policy

**论文：** [arXiv:2608.29896](https://arxiv.org/abs/2608.29896) · **原始代码：** [EMERGE-Policy/EMERGE-Policy](https://github.com/EMERGE-Policy/EMERGE-Policy) · **许可与适配：** [来源说明](#来源与实现范围)

方法 ID：`emerge_policy`。配置入口：[settings.yaml](settings.yaml)；算法组件：[components.yaml](components.yaml)；部署配置：[runtime.yaml](runtime.yaml)。

主 Agent 维护计划和恢复分支，独立验证角色提供执行前、执行中、执行后的证据。默认配置启用历史整合和逐步监控；感知委托需显式配置。

## 准备与运行

默认配置使用 LIBERO spatial task 0 和结构化模型服务。先按[环境指南](../../../environment/README.md)安装仿真与资产，再在 [runtime.yaml](runtime.yaml) 设置 operator/verifier 服务。两者可使用同一模型服务，但分别调用并记录。

```bash
robouse-rsi methods run emerge_policy --dry-run
robouse-rsi methods run emerge_policy
robouse-rsi ui
```

RoboDojo 需要对应的双臂动作或策略委托接口。VLA 委托示例见 [emerge_policy_robodojo.yaml](../../recipes/experiments/emerge_policy_robodojo.yaml)；该示例的工作流与默认完整计划控制配置分别选择。

## 配置入口

[settings.yaml](settings.yaml) 选择共享 `AgentWorkflow`，通过 `workflow.control` 启用计划控制。执行循环、状态存储和角色调用由公共库提供。

| 文件 | 修改内容 |
| --- | --- |
| `settings.yaml → components.loop.workflow.control.plan/recovery` | 计划长度、工具文档读取要求、恢复策略、恢复次数和深度 |
| `components.yaml → components.plan_verifier.workflow.control.checks` | 验证角色、执行前检查、执行中监控及频率 |
| `components.yaml → components.history_archive.workflow.control.context` | 历史整合阈值与保留数量；其他方法可不加载它 |
| `prompts/controller.md` | 主 Agent 的行为指导 |
| `prompts/verification.md` | 独立验证角色的判断标准 |
| `prompts/perception.md` | 可选感知角色的提示词 |
| `components.controller.agent.allowed_tools` / `execution` / 公共 actions 预设 | 动作契约、允许的工具与执行预算 |
| `runtime.yaml` | 模型服务连接与角色绑定；模型名、环境任务在 settings.yaml |

`settings.yaml` 中的工具名映射保留 `emerge.plan/tool/mode`，与现有控制提示词兼容。其他方法默认使用 `plan.create/tool/mode`。`workflow.py` 仅兼容旧的 `method: emerge` 部署入口，不包含第二套算法。

## 共享实现

- `orchestration/workflows/agent.py`：共同的 Agent 循环，可选计划控制。
- `orchestration/planning/control.py`：检查时机、恢复和重新规划。
- `orchestration/planning/verified_plan.py`：计划推进、恢复栈、事实和证据约束。
- `orchestration/agents/planned.py`：补充计划上下文，保留所选 Agent 及会话。
- `evaluation/verification/plan.py`：独立验证角色。
- `execution/tools/guards.py`：工具调用前后检查。
- `runtime/recording/plan.py`：状态和证据文件。

执行后验证始终开启，完成子目标必须有同一目标的通过证据。`before_action` 和 `during_execution` 可分别设置；失败后的 `strategy` 可选 `branch`（压入恢复分支）或 `retry`（保留原目标重试）。恢复失败达到 `replan_after` 后返回规划模式。

可选感知委托在 `control.perception` 设置 `role`、`instructions_file` 和可选的 `geometry_tool`，复用执行配置中的分割和只读几何工具。它不重新实现分割或几何算法。

## 扩展共享工作流

自定义方法可以通过配置选择共享工作流能力，无需导入 EMERGE 的 Python 模块。各个已命名方法的预设只表达其自身方案；组合实验应建立单独的方法或实验配置。

`components.history_archive.workflow.control.context` 是可选历史处理，不是启用工作流的前提。持久会话由供应商维护历史，不能同时开启这里的历史截取。任务/全局经验库仍由 `components.history.memory.experience` 独立配置。

远程原语内部的每一步不经过本地执行器，无法逐步监控。`checks.unmonitored_tools` 默认 `reject`；显式选择 `boundary` 后，这些原语仅做调用前后检查，经本地执行器运行的 VLA 动作仍按步监控。

## 过程与结果

模型建立计划，读取工具说明并选择执行模式后才获得动作权限。子目标推进要求同一活动目标的通过证据；恢复分支通过后返回父目标，父目标仍须独立验证。`unknown` 不算通过。

状态和证据保存于 episode 的 `method-state/emerge/`，可按回合核对计划、验证结论和恢复栈。验证是模型判断，整体成功以 benchmark 评分为准。独立专家调用是等待式调用；当前历史整理是程序处理，不额外建立一个记忆模型。

可选感知角色使用实际分割与几何测量。RoboDojo 的 RGB-D 反投影与 VGGT 不是同一实现，使用时应在配置和实验中注明。当前不提供 Cosmos/Robometer 候选评分链；通用 imagination 接口不能替代该模型链。

## 提示词修改入口

主 Agent 的提示词入口是 `components.yaml → components.controller.agent.instructions_file`；验证提示词在 `components.yaml → components.plan_verifier.workflow.control.checks.instructions_file`。`prompts/perception.md` 是可选感知角色的样例，默认没有绑定该角色；启用时还需配置角色服务和 `control.perception`，只编辑文档不会启用额外 Agent。

## 来源与实现范围

| 项目 | 说明 |
| --- | --- |
| 参考版本 | [`d6d0a2e2016ce`](https://github.com/EMERGE-Policy/EMERGE-Policy/tree/d6d0a2e2016ce363be8a9c5352c849a161291aef) |
| RoboUse-RSI 实现 | 适配知识文档、计划协调、验证和通用提示；通过公共组件组织恢复与可选感知委托，不包含 Cosmos/Robometer 完整候选评分链 |
| 许可 | 保留上游 [`docs/LICENSE` 的 Apache-2.0 副本](../../../LICENSE)；同版本包元数据声明 MIT，差异与修改范围见 [NOTICE](../../../THIRD_PARTY_NOTICES.md#emerge-policy) |

使用本方法开展研究时请引用原工作。未将许可元数据差异改写成统一授权，未将可选替代模型链标为原论文实现。
