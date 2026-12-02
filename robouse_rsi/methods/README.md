# 运行、配置与扩展方法

八种参考方法都可以用 `robouse-rsi methods run <方法名> --dry-run` 预览。要比较一个参数，继承参考配置即可。要长期维护自己的实现，可在可编辑安装的源码中复制方法。

```bash
robouse-rsi methods list
robouse-rsi methods create my_method --from robo_icl
robouse-rsi methods run my_method --dry-run
```

复制后在 `robouse_rsi/methods/my_method/` 修改。目录和方法 ID 使用小写 `snake_case`，展示名称保留原拼写。

| 文件 | 修改时机 |
| --- | --- |
| [settings.yaml](spotter/settings.yaml) | 方法入口。设置名称、任务和工作流，选择 Runner，将职责绑定到命名组件 |
| [components.yaml](spotter/components.yaml) | 定义 Agent、Context、Execution、Evaluation 和 Learning 的具体实现、提示词和算法参数 |
| `runtime.yaml` | 配置所用执行后端、服务、连接和资源 |
| `prompts/*.md` | 修改角色指令、可见信息的表达或输出要求 |
| `prompts/render.py`（按需） | 在 RoboICL 和 RoboProbe 中，把模板与当前任务、动作约定或历史格式组合成模型输入 |
| 可选 Python 文件 | 通过工厂接入自定义历史选择、策略、工作流或装配逻辑 |

PyRUA-Lean、HexaShell 和 EmbodiedEVO 通过配置调用库中的执行或学习组件。其他方法还提供局部扩展，例如 [RoboICL 的历史选择](robo_icl/memory.py)、[Spotter 的监督示范选择](spotter/examples.py) 和 [HarnessVLA 的探索配置](harness_vla/campaign.py)。新方法可以从最接近的一种复制，只编辑对应的入口。

## 只改一个实验变量

例如，RoboICL 默认用一条专家轨迹。把以下内容保存为 `zero_shot.yaml`，即可复用它的模型、历史选择、任务和动作块长度，仅关闭示范。

```yaml
schema_version: 3
extends: robouse_rsi/methods/robo_icl/settings.yaml
components:
  policy:
    execution:
      shots: 0
```

```bash
robouse-rsi methods run --config zero_shot.yaml --dry-run
```

对照两份预览中的 `shots`、`memory_capacity` 和 `action_horizon`。实际运行前需准备模型、基准资产以及 one-shot 条件的专家轨迹。要确认示范确实进入对应请求，还可检查运行中保存的模型输入。[RoboICL 设置](robo_icl/settings.yaml) · [轨迹查看器](../ui/README.md)

## 配置规则

- `extends` 继承实验，`defaults` 依次加载公共片段，当前文件最后覆盖。映射递归合并，列表整体替换。省略字段会继承原值，`null` 删除继承项，`false` 显式关闭开关。
- `components_file: components.yaml` 引入本方法的组件定义。工作流专用组件在 `settings.yaml` 中声明，两个文件中的组件名须唯一。
- `components` 定义有名称的实现，`roles` 将职责绑定到组件。一个组件可承担多项职责，工作流决定调用顺序和次数。删除组件时须同时更新职责引用。
- `implementation` 表示程序或模型实现。`protocol` 声明交互方式，可选 `direct`、`tool_call`、`action_chunk`、`delegation`、`events`。实际可用组合取决于 Runner 支持的协议。
- `agent.role` 选择模型服务绑定，`allowed_tools` 限定 Agent 可调用的工具。工具执行器负责校验参数和预算。`--dry-run` 用于检查配置，真实运行才能验证外部服务和方法效果。

[配置字段模板](template.yaml) · [服务与角色绑定](../runtime/services/README.md) · [工作流注册](../orchestration/registry.py)

## 修改参考方法

| 方法 | 关键修改点 |
| --- | --- |
| [RoboProbe](robo_probe/README.md) | `components.policy.execution.prompt_files` 修改控制指令，`memory.py` 选择历史索引 |
| [RoboICL](robo_icl/README.md) | `components.history.memory` 设置历史选择，`components.policy.execution` 设置示范数和动作窗口 |
| [PyRUA-Lean](pyrua_lean/README.md) | `components.coder.execution.prompt_file` 修改每次代码提交的指令 |
| [HexaShell](hexa_shell/README.md) | `components.coder.execution.system_prompt_files` 选择机器人 API 说明，代码会话决定可用能力 |
| [HarnessVLA](harness_vla/README.md) | 分别配置任务与全局经验、探索次数和提炼器 |
| [EMERGE-Policy](emerge_policy/README.md) | 分别配置主 Agent 和验证角色的提示词，以及失败后的计划恢复 |
| [Spotter](spotter/README.md) | 在 `components.reviewers.verification.supervision.prompt_files` 中分别设置筛查、确认、修复和复核指令 |
| [EmbodiedEVO](embodied_evo/README.md) | `components.executor.execution.code_session` 设置探索或测试阶段及可写、冻结知识目录 |

## 接入自己的实现

| 扩展点 | 实现约定 |
| --- | --- |
| 工作流 | 工厂返回带 `context_kind` 和 `run(context)` 的对象，类型与运行器匹配 |
| 决策与上下文 | 程序 Agent 提供 `decide(...)`，ContextBuilder 提供 `build(...)`。历史选择器遵循当前后端的历史接口 |
| 验证与学习 | 在线判断使用 `verify(...)`，独立提炼器使用 `extract(evidence, ...)`。主 Agent 也可从反馈生成知识，经知识工具保存 |
| 装配 | 通用 Agent 后端支持 Python 工厂构造组件；其他后端遵循各自的动作、会话或监督协议 |

自定义工厂运行受信任的 Python 代码。组件的服务权限、执行预算以及冻结知识的读写约束由对应后端检查。接入上游方法时，在方法 README 中注明固定版本、移植或独立实现的范围及许可。[工作流开发](../orchestration/README.md) · [来源与许可](../../docs/provenance/README.md)
