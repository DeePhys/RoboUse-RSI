# 配置和扩展方法

`settings.yaml` 定义命名组件和功能绑定，`runtime.yaml` 定义服务、资源和连接，`prompts/` 保存指令。公共工具接口通过预设复用，方法目录只保留配置、提示词和独有算法。设计说明见 [功能组合](../../docs/functional-composition.md)。

## 目录与命名

```text
methods/
├── README.md                 # 使用指南与目录约定
├── catalog.py                # 发现、读取和复制方法
├── template.yaml             # 配置结构说明，不是完整运行配置
├── example/                  # 可复制、可 dry-run 的入门方法
├── examples/                 # 继承方法的配置变体，按功能前缀排列
├── robo_icl/                 # 以下为八种参考方法
├── robo_probe/
├── pyrua_lean/
├── hexa_shell/
├── harness_vla/
├── emerge_policy/
├── spotter/
└── embodied_evo/
```

每个方法使用相同的文件职责；Python 扩展按需增加，不要求每种方法填满五个功能目录：

| 文件 | 内容 | 何时修改 |
| --- | --- | --- |
| `method.yaml` | 展示名称与简介 | 注册方法的介绍 |
| `settings.yaml` | 组件、职责绑定、算法参数和运行预算 | 构造或比较方法 |
| `runtime.yaml` | 后端部署默认值、模型服务、环境连接和资源路径 | 适配运行机器 |
| `prompts/*.md` | 模型实际收到的指令片段 | 调整角色、规则或输出指导 |
| `README.md` | 方法入口、扩展点与验证要求 | 说明如何使用和修改 |
| `memory.py` | 方法特有的历史选择与记忆视图 | 自定义 anchor、keep/skip 等机制 |
| `prompt_rendering.py` | 选择提示词片段、绑定动态变量 | 有条件式提示词组装时 |
| `policy.py` 或 `policy/` | 方法特有的决策协议 | 扩展策略；多种协议才拆目录 |
| `campaign.py` | 探索、学习、冻结、测试阶段的配置装配 | 方法包含跨回合阶段时 |
| `assembly.py` | 调用公共库构造组件 | 声明式配置不足或展示 Python 装配时 |

`runtime.yaml` 仍可包含后端必需的默认参数；方法实验差异集中在 `settings.yaml`，避免同一个参数在两个文件反复调整。

- 目录、Python 文件、YAML 文件和方法 ID 使用小写 `snake_case`；论文展示名称写入 `method.yaml.title`。例如 RoboICL 对应 `robo_icl`，EMERGE-Policy 对应 `emerge_policy`。
- 配置变体使用 `<功能>_<用途>.yaml`，功能前缀为 `orchestration`、`context`、`execution`、`evaluation`、`learning`。前缀表示主要修改点，不限制职责组合。
- 提示词按含义命名，正文放在 Markdown 文件；拼接顺序由配置列表决定，不依赖文件编号。
- 工厂函数按实际职责命名，例如 `assembly.build`、`campaign.prepare`。只有确实实现工作流协议的代码才命名为 `workflow.py`。
- `example/` 是 `methods create` 默认复制的完整方法；`examples/` 只存局部配置变体，用 `methods run --config ...` 运行。

当前参考方法的 Python 扩展：RoboICL 和 RoboProbe 提供记忆、提示词组装和策略；HarnessVLA 提供 `campaign.py`；EMERGE 的 `workflow.py` 保留旧部署的兼容入口。其余参考方法通过配置调用公共实现。

## 从一个方法开始

```bash
python -m openrsi methods list
python -m openrsi methods create my_method --from robo_icl
python -m openrsi methods run my_method --dry-run
python -m openrsi methods run my_method
```

复制会保留注释，并重绑本地工厂、导入和提示词路径。`--dry-run` 检查配置，展示后端参数和 `composition` 职责绑定，不启动模型或环境。独立实验使用 `methods run --config /path/to/experiment.yaml`。

[模板](template.yaml) 展示基本结构，[配置示例](examples/README.md) 展示局部替换。八种参考方法和 example 使用同一 schema v3；schema v1/v2 仍兼容。

## 按名字修改组件

```yaml
schema_version: 3
extends: ../robo_icl/settings.yaml
environment:
  task: align_blocks
  seed: 0
  layout: 0
components:
  history:
    memory:
      count: 6
      retain_latest: true
  policy:
    execution:
      shots: 1
      memory_capacity: 6
      action_horizon: 10
```

`shots: 0` 是无专家示范对照。这里继承已有组件的实现和协议，只覆盖实验参数。修改 `components.history.memory.factory` 替换选择器；修改 `components.policy.execution.policy_factory` 替换策略。模型与程序可以实现相同功能，但必须遵守相同的输入输出和执行约束。

完整定义中，一个组件包含 `implementation: code/model`、`protocol` 和实际功能设置：

```yaml
components:
  controller:
    implementation: model
    protocol: tool_call
    agent:
      role: operator
      instructions_file: prompts/controller.md
      allowed_tools: [robot.execute_chunk]
      max_calls: 1
roles:
  orchestration: controller
  execution: controller
```

这是结构片段，仍需配置环境、工具、运行器。`roles` 只绑定职责，不定义执行顺序，也不重复发起模型调用。一个组件可以承担多个职责，一个职责可以引用多个组件。`agent.role` 是服务名称，与五类功能职责不同。

| 位置 | 控制内容 |
| --- | --- |
| `defaults` | 公共接口和配置片段，按顺序合并 |
| `runner` | 运行协议及部署文件 |
| `environment` / `model` | 任务与模型参数 |
| `components.<name>.agent` | 模型 Agent 或程序工厂、指令、工具权限 |
| `components.<name>.workflow` | 顺序、检查恢复、并行监督等流程 |
| `components.<name>.memory` | 历史选择、经验库、知识访问 |
| `components.<name>.context` | 通用 Agent 的自定义上下文构造器 |
| `components.<name>.execution` | 动作、代码会话、VLA、Skill、委托、预算 |
| `components.<name>.verification` | 判断实现、规则、风险阈值与修复设置 |
| `components.<name>.learning` | 探索与提炼的配置钩子 |
| `roles` | orchestration / context / execution / evaluation / learning 的组件引用 |
| `assembly` | 可选的 Python 装配入口；普通组件配置足够时省略 |

协议包括 direct、tool_call、action_chunk、delegation、events。它们声明已有接口，不提供任意计算图调度。不同 runner 保留各自的会话、动作、预算及线程约束。

## 继承和空值

合并顺序为父实验、defaults 列表、当前文件。公共 schema v2 预设可以继续提供工具 Schema；新的方法参数建议放在命名组件里。

- 对象递归合并；列表整体替换；空对象不清空父配置。
- 省略字段保留继承值，`null` 删除继承项，`false` 是明确开关。
- recent 改为 full 时写 `memory: {name: full, count: null}`，保留在原命名组件下面。
- 删除整个组件时须同步调整 roles。编译器拒绝悬空引用、重复引用和未绑定组件。
- 不同组件可以设置同一子系统的不同参数，但不能争抢同一参数。需要覆盖时修改原组件。
- 删除设置不保证关闭后端默认功能，应使用实际开关，并检查工作流依赖。

路径按照声明文件解析；`openrsi/config/...` 和包提示词可随安装使用。部署路径仍遵循各后端约定。没有引入 Hydra 插值。

`load_method()` 返回兼容的内部结构，`prepare_method()` 返回最终运行配置和职责映射。旧版平铺覆盖仍被支持，并在 composition 的 overrides 中显示；不要同时使用两种方式设置同一个实验参数。

## 公共实现与方法扩展

| 扩展 | 接口 |
| --- | --- |
| 工作流 | `factory(**parameters)` → 提供 `context_kind` 和 `run(context)` |
| 程序 Agent | `factory(services, tools, policy, **settings)` → `decide(request, **options)` |
| 上下文 | `factory(memory, services, **settings)` → `build(observation=..., capabilities=..., feedback=..., trigger=...)` |
| Agent/轨迹历史 | `configure(maximum)`、`build(records, current_step, episode_id, start_step=0)`；ICL 还需要 replay/schedule |
| RoboProbe 历史 | `select_indices(records)` |
| 在线验证器 | `factory(services, policy, **settings)` → `verify(request, **options)`，返回 verdict、reason |
| 经验提炼器 | `factory(services, **settings)` → `extract(evidence, cell=..., images=..., **options)` |
| 执行/验证配置钩子 | `factory(config, **parameters)` → 运行配置 |
| 学习配置钩子 | `factory(prepared_run, **parameters)` → PreparedMethod，可构造 campaign |
| Python 装配 | `build(config, services, directory, *, workflow, session=None, **settings)` → AgentComponents |

工厂加载可信 Python，不提供沙箱。`name` 和 `factory` 二选一。配置钩子在启动阶段运行，与在线 Agent、验证器和提炼器不同。自定义 Agent 仍受工具权限、返回格式和预算限制。

`memory.experience` 管理任务/全局经验；`memory.knowledge` 管理 Skill/Lesson 的发布和冻结。ContextBuilder 只改变本轮决策输入，不删除完整记录。原生工具会话自己管理历史，不支持附加普通历史截断或 ModelContext。

## 提示词入口

以下路径均从 settings.yaml 顶层起算：

| 方法 | 指令位置 |
| --- | --- |
| RoboICL、RoboProbe | `components.policy.execution.prompt_files` |
| PyRUA-Lean | `components.coder.execution.prompt_file` |
| HexaShell | `components.coder.execution.system_prompt_files` |
| HarnessVLA、EmbodiedEVO、EMERGE | `components.controller.agent.instructions_file` |
| EMERGE 验证角色 | `components.plan_verifier.workflow.control.checks.instructions_file` |
| Spotter | `components.reviewers.verification.supervision.prompt_files` |

提示词正文位于 prompts/*.md。支持的模板使用 `{{name}}`，不执行 Python；切换为内联 `instructions` 时将继承的 `instructions_file` 设为 null。修改提示词不会自动改变工具能力；Schema、权限和数值约束来自实际注册。

## 验证与范围

默认方法保持各自的工作流、模型调用和探索设置。组合新机制应另建实验，不改写参考方法的含义。新工厂先通过接口和行为测试，再在相同模型、工具、环境、seed 和预算下比较任务效果、时间和调用成本。

代码/模型互换示例接入通用 agent 后端；ICL、native cells、motion 和并行监督保留已有后端。配置测试不等于论文效果复现。

## 让同一个 Agent 管理上下文和学习

[context_agent_managed.yaml](examples/context_agent_managed.yaml) 接入 WorkingContext：主 Agent 调用 context.read / context.replace 编辑工作文档，memory.read 读取完整经历，knowledge.write 保存自己总结的 Skill/Lesson。workspace 是程序提供的操作能力，模型负责何时编辑、如何整理；没有强制新增一次整理模型请求。

这与 context_model_selection.yaml 的独立模型筛选不同。原始记忆、任务和当前观测不能由 context.replace 改写；详见 [功能策略与实现边界](../../docs/agent-controlled-functions.md)。

## 原有路径的调整

八种方法统一使用以下目录和方法 ID。`methods list`、`methods show` 输出标准名称；旧名仍可用于 `methods run/show` 和 `methods create --from`，复制后的工厂和资源引用会绑定到新方法。

| 论文名称 | 目录 / 方法 ID | 兼容旧名 |
| --- | --- | --- |
| RoboICL | `robo_icl` | `roboicl` |
| RoboProbe | `robo_probe` | `roboprobe` |
| PyRUA-Lean | `pyrua_lean` | `pyrualean` |
| HexaShell | `hexa_shell` | `hexashell` |
| HarnessVLA | `harness_vla` | — |
| EMERGE-Policy | `emerge_policy` | `emerge` |
| Spotter | `spotter` | — |
| EmbodiedEVO | `embodied_evo` | — |

兼容别名只用于方法目录查询，不创建旧目录或旧 Python 包。外部配置中的 `openrsi.methods.<旧名>` 工厂、`methods/<旧名>/...` 路径和 `extends` 需要改用标准名称。底层后端命令、协议标识、已有环境目录和记录字段不属于方法 ID，不随目录改名。

方法内部文件也按职责统一。旧的外部配置如引用以下文件或工厂，需要同步更新；仓库内引用已更新：

| 原路径 | 当前路径 |
| --- | --- |
| `example/build.py` / `example.build:build` | `example/assembly.py` / `example.assembly:build` |
| `harness_vla/workflow.py` / `harness_vla.workflow:prepare` | `harness_vla/campaign.py` / `harness_vla.campaign:prepare` |
| `roboicl/prompts.py`、`roboprobe/prompts.py` | `robo_icl/prompt_rendering.py`、`robo_probe/prompt_rendering.py` |
| `hexashell/prompts/01_rules.md`、`02_world.md`、`03_api.md` | `hexa_shell/prompts/` 下的 `rules.md`、`world.md`、`api.md` |
| `hexashell/prompts/04_seeing.md`、`05_acting.md`、`06_checking.md` | `hexa_shell/prompts/` 下的 `perception.md`、`actions.md`、`verification.md` |

配置示例的新旧文件名见 [配置示例](examples/README.md)。
