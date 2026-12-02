# Spotter

**论文：** [arXiv:2609.36808](https://arxiv.org/abs/2609.36808) · **原始代码：** [zqc3117/Spotter](https://github.com/zqc3117/Spotter) · **许可与适配：** [来源说明](#来源与实现范围)

方法 ID：`spotter`。配置入口：[settings.yaml](settings.yaml)；部署配置：[runtime.yaml](runtime.yaml)。

Spotter 在策略执行期间筛查风险。专家模型确认需要接管时，运行器执行修复动作，随后将控制交回策略并检查下一窗口。本页使用 RoboDojo；RoboCasa 与 RoboTwin 的启动方式见[成对监督实验](../../orchestration/supervision/README.md)。

## 准备与运行

准备 RoboDojo 仿真、已启动的匹配策略服务，以及 screen/judge 模型服务。在 [runtime.yaml](runtime.yaml) 设置服务连接，在 settings.yaml 中设置任务，在 components.yaml 中设置干预预算。

```bash
robouse-rsi methods run spotter --dry-run
robouse-rsi methods run spotter
robouse-rsi ui
```

预览只检查配置。底层宿主与策略服务的完整命令见 [RoboDojo 监督部署](../../orchestration/supervision/NATIVE.md)。

## 配置位置

[settings.yaml](settings.yaml) 定义工作流与职责绑定，[components.yaml](components.yaml) 定义算法组件，[runtime.yaml](runtime.yaml) 配置服务和资源。设置位于 `components.<名称>`，`roles` 绑定五类功能职责；公共接口通过 `defaults` 加载。完整结构见 [配置指南](../README.md)。

本方法的组件：`loop`、`executor`、`reviewers`、`review_history`、`intervention_rules`。共享职责不会额外发起调用。

| 字段 | 作用 |
| --- | --- |
| `components.loop.workflow.screening` / `screen_every` | 是否筛查以及筛查频率 |
| `components.loop.workflow.verify_repairs` | 修复后是否验证 |
| `components.executor.execution.supervision.bounded` | true 允许异步筛查与下一窗口重叠；false 同步等待当前筛查 |
| `components.intervention_rules.verification.supervision.confirm_windows/max_interventions` | 升级确认与干预预算 |
| `bindings.screen` / `bindings.judge` | 轻量筛查器和专家模型 |

## 实现与扩展

公共流程位于 `orchestration/workflows/window_supervision.py`，执行与线程管理在 [窗口监督 Runner](../../runtime/runners/window_supervision.py)。方法不复制这个循环。

| 文件 | 修改内容 |
| --- | --- |
| `settings.yaml` | 是否筛查、是否验证修复、工作流选择 |
| `components.yaml → components.executor.execution.supervision` | 窗口长度、是否有界并行 |
| `components.yaml → components.review_history.verification.supervision.history` | 遥测和历史评审保留范围 |
| `components.yaml → components.intervention_rules.verification.supervision` | 风险阈值、连续确认次数、触发规则工厂 |
| `components.yaml → components.intervention_rules.verification.supervision` | 干预预算、恢复策略工厂 |
| `components.yaml` 的 `components.reviewers.verification.supervision.prompt_files` 与 `prompts/` | common、screen、judge、repair、verification 的角色指令 |

`judge.md` 说明继续、修复、终止的判断；`repair.md` 说明如何修复。修复后的观察验证不加载 repair 指令，输出契约也禁止再次立即修复。原有把修复说明写在 judge 中的配置仍能加载。

自定义判断规则实现 `factory(threshold, confirmations, **settings)`，对象的 `update(verdict)` 返回 bool；在 `components.yaml → components.intervention_rules.verification.supervision` 的 `criteria.factory` 指向它。自定义恢复策略实现 `factory(review, verification, **settings)`，返回已有 `InterventionStrategy` 接口：`intervene(request)`。可继承公共 `PlanReviewStrategy` 调整判定或计划，在 `components.yaml → components.intervention_rules.verification.supervision` 的 `recovery.factory` 指向它。

规则不持有机器人或执行器。运行器负责执行修复、记录实际采用的计划、清空策略旧预测并交还控制。当前窗口接口支持 continue、stop 和有界 repair_plan；不支持的 replan 或越界动作会报错。增加新的修复动作类型还需要对应执行适配器，不能只改 prompt。

## 结果查看

沿阶段事件查看策略窗口，再定位筛查、专家确认、接管、修复、交还与复核记录。异步结果保留被审查的窗口；收到结果时机器人可能已进入下一窗口，不能用结果返回时间代替观测时间。

查看修复效果时，选择接管后的第一个策略窗口，比较修复前后的观测。这个窗口只做验证。若回合已结束且没有下一窗口，记录会标为无法验证。查看接管事件可统计实际干预次数，查看环境评分可统计任务成功率。

## Prompt 与历史

`prompts/common.md` 是共同说明；`screen.md` 定义初筛，`judge.md` 定义继续／修复／终止判断，`repair.md` 说明修复动作，`verification.md` 定义修复后的观察判断。分别通过 `components.reviewers.verification.supervision.prompt_files` 选择。

`review_history` 配置遥测窗口和最近评审历史，完整原始记录仍保留。screen 可以使用轻量本地 VLM，也可绑定其他生成服务；是否轻量以及延迟收益由实际模型和测量决定。

[监督实验配置](../../orchestration/supervision/EXPERIMENTS.md) · [来源与许可](../../../THIRD_PARTY_NOTICES.md#spotter)

## 来源与实现范围

| 项目 | 说明 |
| --- | --- |
| 参考版本 | [`e90090cbbd62`](https://github.com/zqc3117/Spotter/tree/e90090cbbd625d27f140b771cf72dfe0110b4a9d) |
| RoboUse-RSI 实现 | 迁入并适配筛查、专家确认、监督记忆和恢复流程；默认 RoboDojo 配置使用共享策略与控制接口，不等同于原论文 RoboCasa 设置 |
| 许可 | [MIT](../../../licenses/Spotter-MIT.txt) · [修改说明](../../../THIRD_PARTY_NOTICES.md#spotter) · [第三方声明](../../../THIRD_PARTY_NOTICES.md#spotter)；其中 RPent 派生部分仍适用 [Apache-2.0](../../../LICENSE) |

发表结果时请引用 Spotter，并记录监督模型、示范库版本、窗口长度和干预预算。

启用 one-shot 复核时，`components.yaml` 的 `review_history.verification.supervision.example_loader` 指向[样例选择实现](examples.py)。该实现优先匹配任务，再按任务组与策略族回退，并交替选择修复与成功样例。自定义加载函数接收 `bank, *, family, task, count`，返回带图像附件的有序示范条目。
