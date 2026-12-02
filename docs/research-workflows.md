# 研究流程：场景、执行与知识产物

RoboUse-RSI 将“如何改进方法”与“如何执行当前任务”分开。一次研究运行可以包含多个场景、多次尝试和独立测试；内层仍使用现有 Agent、工具、模型服务和 benchmark 记录。

```mermaid
flowchart TD
    C[配置与 CLI] --> O[Orchestration：外层 Campaign]
    O --> R[CampaignRunner：创建独立 Trial]
    R --> I[Orchestration：内层 Agent / Exploration]
    I --> A[公共子系统：决策、记忆、计划、检测、工具]
    A --> S[runtime/services → integrations：模型与 benchmark]
    S --> E[真实评分与统一交互记录]
    E --> O
    O --> K[知识工作区 → 冻结快照]
    K --> T[新场景 Test：只读知识、全新会话]
    T --> E
```

首次运行可从[冻结经验与空快照的配对实验](paired-knowledge.md)开始。示例随库生成配置，包含探索、冻结和两个独立测试回合。

## 各层负责什么

| 需求 | 位置 | 当前接口 |
| --- | --- | --- |
| 选择下一场景、尝试次数、何时冻结与测试 | `orchestration/workflows/campaign.py` | `trial / freeze / finish` |
| 单场景尝试、反思、经验发布 | `orchestration/workflows/exploration.py` | `attempt / reflect / publish` |
| 决策、原语调用与反馈 | 内层方法、`orchestration/agents` | 现有 Agent 契约 |
| 计划分支、知识读写、候选评分 | `orchestration/planning`、`memory`、`execution/tools` | 可复用算法和工具 |
| 运行隔离、取消、资源释放、日志 | `orchestration/campaign/runner.py` 及各 Trial 执行器 | `orchestration/campaign/contracts.py` |
| 模型和环境协议 | `integrations` | 现有服务与 benchmark 适配器 |

运行前需要准备内层方法的模型、仿真资产和服务；项目不附带已学习的任务程序或历史记忆。

## 启动跨场景流程

以下命令使用外部资产包的 Campaign 配置。先将 `ROBOUSE_RSI_ASSETS` 设为包含 `robouse_rsi/config/embodied_evo.campaign.yaml` 的目录。

```bash
# 只解析和校验，不启动模型/环境，不创建实验文件
python -m robouse_rsi campaign \
  --config "${ROBOUSE_RSI_ASSETS}/robouse_rsi/config/embodied_evo.campaign.yaml" --dry-run

# 使用装有对应 benchmark 的 Python 环境执行
python -m robouse_rsi campaign \
  --config "${ROBOUSE_RSI_ASSETS}/robouse_rsi/config/embodied_evo.campaign.yaml"
```

此示例在 LIBERO 的 task 0 和 task 1 中依次探索，冻结两者共有的知识，再用 task 0 的新 seed 开始测试。运行前准备模型、仿真器和任务资产。完成后从 Test 回合读取环境给出的任务评分。

每个 stage 使用 `config_file` 指定内层方案，路径相对 campaign YAML；`overrides` 递归合并字典，列表整体替换。内层配置中的其他路径沿用原有解析方式。也可直接使用内联 `config`。

- `executor: agent`：单次 Agent 运行，可调用动作原语、VLA 或代码工具。
- `executor: exploration`：完整执行原有尝试—反思—发布流程。
- `attempts`：该场景最多重复几次，默认 1；每次创建新服务会话及 Agent 状态。
- `stop_on_success`：是否在真实成功后跳过该 stage 的剩余尝试，默认 false。
- `reset`：传给环境的明确重置参数。场景/任务切换由各 stage 的 benchmark 配置控制。
- `knowledge: {name: shared, access: write/read}`：显式共享工作知识或只读快照。

Campaign 按配置顺序选择场景。每个新 Trial 会创建一次独立尝试，Trial 内能否 reset 由方法决定。若需自适应选场景，请实现自定义外层方法。EmbodiedEVO 原版在固定 Playground 学习，冻结后才采样并封存 Test 场景；默认 Campaign 需预先配置场景。

## 两种知识协议

| 协议 | 生产方式 | 冻结内容 | 测试侧 |
| --- | --- | --- | --- |
| `skills_lessons` | EmbodiedEvo Agent 调用 `knowledge.write` | `skills/`、`lessons/` 文本和内容哈希 | 新 Python namespace，通过 `knowledge.read` 读取 |
| `experience_corpus` | 现有探索器提炼和发布经验 | 已发布文档、配方及引用资产的快照；排除 `_internal`、`.cache` | `experience.mode=evaluate`，校验固定快照 |

两个协议都将探索产物写入运行目录，并保留各自的文件格式。Campaign 负责冻结，会从内层移除 `knowledge.freeze`。若冻结时没有产物，流程在该阶段报错。冻结后的知识槽为只读，Test 不注册写入工具，测试前后都会检查快照。

比较同一份经验的效果时，固定快照版本，并为每个测试场景显式配置一组空快照对照。快照中也可包含从失败回合提炼的经验。

## 显式计划和想象候选

通用 Agent 配置可增加：

```yaml
planning:
  max_depth: 16
```

并在 `agent.policy.allowed_tools` 开放 `plan.read`、`plan.push`、`plan.resolve`。EMERGE 示例已启用。流程例子：

```text
push(task: 搬运杯子)
  push(task: 抓住杯子)
    push(recovery: 滑落后重新定位)
    resolve(completed, 图像显示杯子已重新定位)
  # 返回“抓住杯子”，再继续执行
```

每轮模型输入都会携带当前计划，即使历史经过 anchor 采样。计划保存到各 episode 的 `method-state/plan.json`，变更同时进入 Runtime 记录；它是当前执行状态，不会自动进入跨任务知识。`PlanStack.from_snapshot` 可恢复计划数据，但不会恢复机器人或自动重放动作。`plan.resolve` 是 Agent 的进度声明，不能替代 benchmark 成功判定。

可选 `planning.imagination` 需要明确绑定：

```yaml
planning:
  imagination:
    predictor_role: world_model
    predictor_operation: predict
    scorer_role: imagined_evaluator
    scorer_operation: score
    max_candidates: 4
```

对应服务必须实现 `{observation, candidate} → prediction` 和 `{observation, candidate, prediction} → {score, reason?}`。同时开放 `plan.imagine`。它逐个预测、评分，返回最高分候选，**不会执行候选**；结果带 `predicted: true`，控制步为 0。服务请求保存在运行记录中。训练机器人动作时，使用实际执行阶段采集的相机帧。

要使用候选评分，请配置预测和评分两个服务，配置生效后才会提供该工具。EMERGE 原版用 Cosmos/Robometer 在 N 个候选中择优，其条件输入和评分接口尚未接入。与 WAM rollout 比较时，记录各自的观测输入、评分来源和动作协议。

## 扩展方法与执行器

外层与内层分别选择 `method`：顶层默认 `campaign`；每个 stage 的 `config.method` 决定内层算法。自定义外层实现 `context_kind="campaign"`、`run(context)`，可在预算内根据 `TrialResult` 选择声明的场景、重复尝试或冻结。按现有 `robouse_rsi.methods` entry point 注册。

其他 harness 可以通过 `orchestration.campaign.contracts.TrialExecutor` 接入：

```toml
[project.entry-points."robouse_rsi.trial_executors"]
my_cells = "my_package.runtime:CellsTrial"
```

执行器实现 `validate(config)` 与 `run(config, directory, *, reset, cancel)`，必须负责生命周期、统一交互记录和原生评分，并返回含布尔 `success` 的结果。只有被配置选中的插件会加载。可以在 Python 中通过 `CampaignRunner(..., executors={...})` 注入执行器。

要从 Campaign 运行独立的 PyRUA 或 HexaShell 仿真宿主，须先为宿主实现并注册 TrialExecutor。PyRUA 的离线候选程序生成、筛选和改写也需要单独实现。

## 输出与结果检查

```text
runs/<实验>/<运行>/
  campaign-config.json        已解析的方案
  campaign.json               当前 stage、逐次结果、知识来源及独立测试统计
  knowledge/<名称>/
    working/                  探索产物
    frozen/                   固定版本
    snapshot.json             协议和内容哈希
  trials/<stage>-001/          常规 RoboUse-RSI 运行目录
    episodes/episode_000/     原有 LLM / Policy / Benchmark / Runtime 记录
      method-state/plan.json  开启 planning 时保存
```

在轨迹查看器中打开 `trials/` 下的运行目录可逐回合回放，Campaign 总览和各阶段状态从 `campaign.json` 读取。图文训练样本和 LeRobot 轨迹由统一导出器另存。重新运行时请指定新目录，Campaign 不支持从中断处自动续跑。

分析经验的效果时，从 `trials` 中选取同一测试布局的有经验组和空快照组，比较环境评分和调用成本。[配对实验与结果读取](paired-knowledge.md#读取结果与成本)

## 组合方法与知识协议

`code_session` 是通用能力配置，独立于 `method.name`。普通 `agent` 或自定义 Agent 工作流也能使用持久 Python 会话与 Skills/Lessons；`embodied_evo` 保留为参考方法预设名称。`phase: playground` 允许产生知识，`phase: test` 只读已冻结知识；权限仍由 Runtime 和知识存储执行，不靠提示词约束。

`context/knowledge/providers.py::KnowledgeProvider` 定义 `bind / freeze / verify`，内置 `skills_lessons` 和 `experience_corpus` 保留各自内容格式。Campaign 只调这些生命周期操作，不知道具体文档布局。Python 接口可通过 `CampaignRunner(..., knowledge_providers={"my_protocol": MyProvider})` 注入实现；配置中的 `knowledge` 选择同名协议。CLI 内置提供上述两种协议。

在每个已启动 trial 的 `trial-result.json` 中，`success: false` 表示环境已评分且任务失败。服务异常则记录 `status: error` 和 `success: null`，Campaign 默认在此停止。统计成功率时单列这些中断回合。
