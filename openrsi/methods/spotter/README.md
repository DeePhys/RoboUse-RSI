# Spotter

方法 ID：`spotter`。配置入口：[settings.yaml](settings.yaml)；部署配置：[runtime.yaml](runtime.yaml)。

策略持续执行，监督链路进行轻量筛查、专家确认、接管修复和修复后验证。此处设置是 RoboDojo 适配，不代表 RoboCasa 原论文实验。

## 本方法的设置

实验参数集中在 [settings.yaml](settings.yaml)，服务连接和资源路径位于 [runtime.yaml](runtime.yaml)。`method.yaml` 只保存名称和简介。设置位于 `components.<名称>`，`roles` 绑定五类功能职责；公共接口通过 `defaults` 加载。完整结构见 [配置指南](../README.md)。

本方法的组件：`loop`、`executor`、`reviewers`、`review_history`、`intervention_rules`。共享职责不会额外发起调用。

| 字段 | 作用 |
| --- | --- |
| `components.loop.workflow.screening` / `screen_every` | 是否筛查以及筛查频率 |
| `components.loop.workflow.verify_repairs` | 修复后是否验证 |
| `supervision.bounded` | 是否允许筛查与下一窗口重叠 |
| `supervision.confirm_windows` / `max_interventions` | 升级确认与干预预算 |
| `bindings.screen` / `bindings.judge` | 轻量筛查器和专家模型 |

## 实现与扩展

公共流程位于 `orchestration/workflows/window_supervision.py`，执行与线程管理在 `orchestration/supervision`。方法不复制这个循环。

| 文件 | 修改内容 |
| --- | --- |
| `settings.yaml` | 是否筛查、是否验证修复、工作流选择 |
| `settings.yaml → components.executor.execution.supervision` | 窗口长度、是否有界并行 |
| `settings.yaml → components.review_history.verification.supervision.history` | 遥测和历史评审保留范围 |
| `settings.yaml → components.intervention_rules.verification.supervision` | 风险阈值、连续确认次数、触发规则工厂 |
| `settings.yaml → components.intervention_rules.verification.supervision` | 干预预算、恢复策略工厂 |
| `settings.yaml` 的 `components.reviewers.verification.supervision.prompt_files` 与 `prompts/` | common、screen、judge、repair、verification 的角色指令 |

`judge.md` 说明继续、修复、终止的判断；`repair.md` 说明如何修复。修复后的观察验证不加载 repair 指令，输出契约也禁止再次立即修复。原有把修复说明写在 judge 中的配置仍能加载。

自定义判断规则实现 `factory(threshold, confirmations, **settings)`，对象的 `update(verdict)` 返回 bool；在 `settings.yaml → components.intervention_rules.verification.supervision` 的 `supervision.criteria.factory` 指向它。自定义恢复策略实现 `factory(review, verification, **settings)`，返回已有 `InterventionStrategy` 接口：`intervene(request)`。可继承公共 `PlanReviewStrategy` 调整判定或计划，在 `settings.yaml → components.intervention_rules.verification.supervision` 的 `supervision.recovery.factory` 指向它。

规则不持有机器人或执行器。运行器负责执行修复、记录实际采用的计划、清空策略旧预测并交还控制。当前窗口接口支持 continue、stop 和有界 repair_plan；不支持的 replan 或越界动作会报错。增加新的修复动作类型还需要对应执行适配器，不能只改 prompt。

## 使用

```bash
python -m openrsi methods run spotter --dry-run
python -m openrsi methods run spotter
```

去掉 `--dry-run` 后会实际启动仿真，要求对应解释器、已运行的策略服务及 screen/judge 服务。可以先用 `methods show spotter` 检查设置。验收应覆盖真实失败、确认、接管、修复验证和归还控制，而不只是成功轨迹。

创建自己的方法见 [示例](../example/README.md)；整体扩展边界见 [方法指南](../README.md)。

## 提示词和记忆

具体入口、可配置字段和输出格式见 [八种方法的代码核对](../../../docs/method-context-design.md)。这些入口按实际运行协议区分；不支持的组合不会自动降级。
