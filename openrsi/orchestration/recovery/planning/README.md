# Intervention：响应决策与计划校验

intervention 接收检测事件，决定如何响应；实际动作、policy 调用、预算、环境锁和记忆写入由 runtime 执行。

```text
观测 / 执行回执 → detection → MonitorResult
                                 ↓
                       InterventionRequest
                                 ↓
                  策略 → InterventionDecision
                                 ↓
               runtime 执行动作 / 重规划 / 停止
                                 ↓
                      回执与事件 → memory
```

| 文件 | 职责 |
| --- | --- |
| `pipeline.py` | 策略依次处理事件；返回替换动作、重规划、停止或明确继续。未处理事件默认停止，也可配置为抛出异常。 |
| `window_review.py` | 有界修复计划 schema、验证和 `PlanReviewStrategy`。reviewer 由外部注入，可使用任意已适配的模型服务。 |
| `*_rules.py` | 对应控制能力的计划校验及可选经验规则；不调用仿真器。 |

`EpisodeRunner` 将干预决定写成零步交互，随后生成的 ICL 上下文可读取原因。
连续执行前重规划受 `max_replans` 限制，避免检测—重规划无限循环。
删除了未被消费的 context_patch/benchmark_command 字段和旧 InterventionInput/Output。

默认 `generic` 配置允许直接抓取、首先调用 policy、连续调用 policy，且不自动改写计划。
控制器故障、动作幅度、执行预算等检查仍保留。可以显式选择：

- `OPENRSI_INTERVENTION_PROFILE=policy_recovery`：要求先修复再交回 policy，先尝试 policy 再手动闭合，并在闭合后抬升。
- `OPENRSI_INTERVENTION_PROFILE=automatic_recovery`：启用 RoboTwin 已有的自动改写和重复失败计划限制；结果中的 `plan_revision` 保存原计划、新计划和理由。
- `OPENRSI_INTERVENTION_CONFIG=/path/intervention.yaml`：用 YAML/JSON 单独设置规则，优先于 profile。字段见 `config/intervention.py`。

这些配置由 runtime 初始化时加载。原 HARD_METHOD_RULES 开关改用上述显式配置。

窗口监督已通过 PlanReviewStrategy 转换干预决定，但其修复能力仍限定为 nudge/rotate/gripper；
其他原语和 policy 调用通过 `execution/tools` 定义能力，由 Runtime 执行。
`orchestration/workflows/episode.py` 与 `window_supervision.py` 分别决定调用时机；干预组件提供响应决定，Runtime 管执行和预算。窗口监督的动作限制不套用到所有 Agent。

## 响应决定如何接回流程

在 `EpisodeWorkflow` 中，执行前的干预可以替换动作、要求重规划或终止；执行后的干预可以终止或执行并记录恢复动作。重规划次数与动作执行由 Runtime 校验，干预组件不会自行推进仿真。

在 `WindowSupervisionWorkflow` 中，流程升级规则决定何时请求专家，修复后验证也由流程安排。修改“如何生成恢复计划”应扩展本组件；修改“何时调用、恢复后先做什么”应扩展 [Methods](../../../methods/README.md)。不同执行入口的响应能力仍以对应上下文为准。
