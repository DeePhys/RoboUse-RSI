# 按功能修改实验

这些示例继承参考方法，只写实验差异。文件以主要修改的功能为前缀，按 orchestration、context、execution、evaluation、learning 分组。参数展示配置能力，不代表论文推荐值或复现结果。完整结构见 [方法指南](../README.md) 和 [模板](../template.yaml)。

```yaml
schema_version: 3
extends: ../example/settings.yaml
components:
  history:
    memory:
      count: 3  # 仅提供最近三个交互，原始记录仍完整保存。
```

| 想改变的功能 | 示例 | 行为 |
| --- | --- | --- |
| 程序替代模型 Agent | [orchestration_code_agent.yaml](orchestration_code_agent.yaml) | 有限步骤程序，共用工具权限、预算、回执和记忆 |
| 主 Agent 委托子 Agent | [orchestration_delegation.yaml](orchestration_delegation.yaml) | 同一环境的有界子循环、子轨迹和实际执行步数 |
| Agent 指令 | [orchestration_prompt.yaml](orchestration_prompt.yaml) | HarnessVLA：文件指令改为内联文本 |
| 失败恢复 | [orchestration_recovery.yaml](orchestration_recovery.yaml) | EMERGE：retry，关闭执行中监控，保留前后检查 |
| 主 Agent 自主管理上下文与知识 | [context_agent_managed.yaml](context_agent_managed.yaml) | 自行重写工作文档、找回原始经历、直接保存 Skill/Lesson，无独立整理模型 |
| 专家示范和 anchor | [context_anchors.yaml](context_anchors.yaml) | RoboICL：1-shot，六个 anchor，同步设置策略容量 |
| 保留/跳过历史 | [context_indices.yaml](context_indices.yaml) | RoboProbe：keep 0、3、6，skip 3，保留最新轮次 |
| 模型选择上下文 | [context_model_selection.yaml](context_model_selection.yaml) | 模型从完整候选历史中选择原始索引，增加一次上下文请求 |
| 冻结知识复用 | [context_readonly_knowledge.yaml](context_readonly_knowledge.yaml) | EmbodiedEVO：Test 阶段只读知识 |
| 最近历史 | [context_recent.yaml](context_recent.yaml) | example：最近三个交互，普通工作流，无独立验证 |
| Python cell 预算 | [execution_python_cells.yaml](execution_python_cells.yaml) | PyRUA-Lean：20 轮，600 秒 |
| API 和图像窗口 | [execution_robot_api.yaml](execution_robot_api.yaml) | HexaShell：六个 API，调整图像预算 |
| 程序替代模型验证 | [evaluation_code_verifier.yaml](evaluation_code_verifier.yaml) | 异常为 failed，正常执行为 unknown；不伪报成功 |
| 监督判断标准 | [evaluation_supervision.yaml](evaluation_supervision.yaml) | Spotter：筛查频率、风险阈值、连续确认次数 |
| 探索、总结、冻结 | [learning_exploration.yaml](learning_exploration.yaml) | HarnessVLA：先探索并总结，再只读执行 |

```bash
python -m openrsi methods run --config openrsi/methods/examples/context_model_selection.yaml --dry-run
python -m openrsi methods run --config openrsi/methods/examples/orchestration_delegation.yaml --dry-run
```

`--dry-run` 不启动模型、环境或探索。真实执行需部署资源；只读知识需要已发布快照。HarnessVLA 探索示例继承同一任务，不能把重跑称为未见任务迁移。orchestration_code_agent 示例仅展示程序调用通路，不是任务解决策略。

## 配置片段和覆盖

较大定义可使用 defaults：

```yaml
schema_version: 3
extends: ../example/settings.yaml
defaults:
  - ./budgets.yaml
components:
  executor:
    execution:
      max_policy_steps: 50
```

同目录 budgets.yaml：

```yaml
schema_version: 3
components:
  executor:
    execution:
      max_decisions: 20
      max_policy_steps: 100
```

最终 max_decisions 为 20、max_policy_steps 为 50，组件的实现和绑定继承自 example。片段需在完整父配置中使用，不能单独启动。

对象递归合并，列表整体替换；null 删除继承项，false 保持为显式开关。删除组件须同步删除职责引用，改算法须移除不兼容参数。RoboProbe 的 skip 优先于 keep，再保留最新轮次；RoboICL 使用不同的轨迹接口，不直接互换选择器。

## 学习器的替换

HarnessVLA 示例中的 `components.exploration.learning` 保留阶段和总结开关。需要程序提炼时，在该段增加：

```yaml
distiller:
  factory: openrsi.methods.my_method.learning:MyLearner
  settings: {}
```

`MyLearner(services=..., **settings)` 实现 `extract(evidence, *, cell, images=(), **options)`。返回值遵守 [Learning](../../learning/README.md) 的草稿协议，并经过同一发布检查。这里的 factory 是用户需要实现的扩展，不是包内预置类。默认不填 distiller 时继续使用 distiller_role 指向的模型服务。

## 文件名迁移

仅调整示例文件名；继承关系、参数和运行协议保持原义。外部命令使用旧文件名时，按下表修改路径。

| 原文件名 | 当前文件名 |
| --- | --- |
| `agent-prompt.yaml` | [orchestration_prompt.yaml](orchestration_prompt.yaml) |
| `code-agent.yaml` | [orchestration_code_agent.yaml](orchestration_code_agent.yaml) |
| `delegated-task.yaml` | [orchestration_delegation.yaml](orchestration_delegation.yaml) |
| `workflow-recovery.yaml` | [orchestration_recovery.yaml](orchestration_recovery.yaml) |
| `agent-managed-context.yaml` | [context_agent_managed.yaml](context_agent_managed.yaml) |
| `model-context.yaml` | [context_model_selection.yaml](context_model_selection.yaml) |
| `memory-recent.yaml` | [context_recent.yaml](context_recent.yaml) |
| `memory-anchors.yaml` | [context_anchors.yaml](context_anchors.yaml) |
| `memory-indices.yaml` | [context_indices.yaml](context_indices.yaml) |
| `knowledge-readonly.yaml` | [context_readonly_knowledge.yaml](context_readonly_knowledge.yaml) |
| `execution-python-cells.yaml` | [execution_python_cells.yaml](execution_python_cells.yaml) |
| `execution-robot-api.yaml` | [execution_robot_api.yaml](execution_robot_api.yaml) |
| `code-evaluation.yaml` | [evaluation_code_verifier.yaml](evaluation_code_verifier.yaml) |
| `verification-supervision.yaml` | [evaluation_supervision.yaml](evaluation_supervision.yaml) |
| `learning-exploration.yaml` | [learning_exploration.yaml](learning_exploration.yaml) |
