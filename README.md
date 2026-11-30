<div align="center">

<h1>OpenRSI</h1>
<p><strong>面向机器人 Agent 与自我改进研究的模块化基础设施</strong></p>
<p>Build methods · Reuse components · Inspect experiments</p>

<p>
  <a href="#设计">设计</a> ·
  <a href="#参考方法">参考方法</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#构建自己的方法">构建方法</a> ·
  <a href="#检查实验过程">实验界面</a> ·
  <a href="#文档">文档</a>
</p>

</div>

**OpenRSI 让研究者在共享的执行、记忆和评估能力上构建机器人方法，并检查每次决策实际使用了什么信息、执行了什么动作、产生了什么结果。** 它支持模型直接生成动作、生成控制代码，以及调用 VLA/WAM，也支持在探索后提炼经验、冻结知识并用于后续任务。

我们关注两个问题：

- **减少重复建设。** 将方法特有的 Prompt、记忆策略和工作流与模型连接、代码会话、机器人控制及记录设施分开；新方法可以复用已有能力，并在明确的接口上扩展。
- **支持机制比较。** 显式配置模型、环境、工具和预算，替换一个组件开展受控实验；同时保留模型输入、执行反馈、任务评分和调用成本，帮助判断改进来自哪里。

## 设计

### 功能划分

![OpenRSI：参考方法组合五类功能组件，共用机器人能力、运行设施和外部接入](docs/figures/openrsi-architecture.svg)

| 功能 | 负责什么 | 代码入口 |
| --- | --- | --- |
| **Orchestration** | 规划、协作、监督接管、失败恢复，以及探索／测试阶段 | [orchestration/](openrsi/orchestration/README.md) |
| **Context** | 保存经历和知识，选择历史、检索经验并组装模型输入 | [memory/](openrsi/memory/README.md) |
| **Execution** | 执行动作、控制程序、Skill 或学习策略，返回实际执行反馈 | [execution/](openrsi/execution/README.md) |
| **Evaluation** | 检测风险、验证结果，统计任务表现与运行成本 | [evaluation/](openrsi/evaluation/README.md) |
| **Learning** | 从执行经历和评估证据中提炼、修订 Skill、Lesson 等可复用内容 | [learning/](openrsi/learning/README.md) |

**功能职责与实现方式分别配置。** 组件可以由程序（Code）或模型（Model）实现，一个组件也可以承担多项职责。例如，RoboICL 的同一次模型调用兼顾规划与动作生成，历史选择则由程序完成。工具调用、动作块、策略委托等通信方式遵循各自的接口约定。组件组合及支持边界见[功能组合指南](docs/functional-composition.md)。

### 代码架构

方法通过配置、Prompt 和可选的 Python 工厂装配公共组件。下图展示组件接口、工作流、状态和执行协议如何连接到共享服务与实验记录。

![OpenRSI 代码架构：方法装配组件接口、工作流与状态存储，通过不同执行协议调用共享服务，并保存实验证据](docs/figures/openrsi-system-design-v6.png)

- **方法定义与装配：** 选择具名组件、绑定职责，并检查接口与协议要求；方法特有机制通过配置或扩展接口接入。
- **运行与状态：** 工作流控制执行与恢复，组件通过接口提供决策、上下文、验证和学习能力。工具调用、动作对话、代码会话和监督保留各自的执行协议，状态存储管理交互历史与知识版本。
- **共享服务与记录：** 服务层连接模型与机器人能力，管理资源生命周期；记录设施保存调用、执行回执、产物和任务结果，为过程检查与受控比较提供证据。

方法定义位于 `methods/`；公共感知与控制位于 `robotics/`；服务、资源和记录由 `runtime/` 管理；模型、仿真器和机器人通过 `integrations/` 接入。完整目录与依赖关系见[代码架构](openrsi/README.md)。

## 参考方法

已完成的 PyRUA-Lean（RoboDojo/RoboCasa365）与 HexaShell（RoboDojo）基线使用
[`openrsi reproduce` 固定版本入口](docs/reference-baselines.md)，保留实际执行代码、
兼容补丁、源码哈希和实验协议。

八个方法目录展示如何使用共享组件表达不同机制。点击方法名称可查看配置、Prompt 和扩展代码。

| 方法 | 可以从中学习的组合方式 |
| --- | --- |
| [**RoboProbe**](openrsi/methods/robo_probe) | 模型生成末端控制目标，根据近期观测和运动回执继续决策 |
| [**RoboICL**](openrsi/methods/robo_icl) | 将专家轨迹和 anchor 选择的在线历史放入模型上下文，再生成动作块 |
| [**PyRUA-Lean**](openrsi/methods/pyrua_lean) | 在持久 Python 会话中执行模型生成的代码，在代码内观察、控制和重试 |
| [**HexaShell**](openrsi/methods/hexa_shell) | 通过机器人 API 编写控制代码，配置可用工具与返回模型的图像窗口 |
| [**HarnessVLA**](openrsi/methods/harness_vla) | 根据任务经验和全局规则组合感知／控制原语与固定 VLA，配置探索和经验提炼 |
| [**EMERGE-Policy**](openrsi/methods/emerge_policy) | 配置计划、独立验证和局部恢复，组织子目标执行与反馈 |
| [**Spotter**](openrsi/methods/spotter) | 在策略执行旁运行监督，确认异常后接管、修复并交回控制 |
| [**EmbodiedEVO**](openrsi/methods/embodied_evo) | 在探索中积累 Skill/Lesson，冻结知识后交给新的 coding agent 读取使用 |

各方法 README 说明所需环境、可配置机制和实现边界。运行参考配置可以研究这些机制；论文效果复现还需匹配原实验的模型、工具、数据与预算。

## 快速开始

### 1. 安装并预览配置

在当前分支的仓库根目录执行（Python ≥ 3.10）：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[runtime]'

python -m openrsi methods list
python -m openrsi methods run robo_icl --dry-run
```

预览会显示解析后的任务、组件、职责绑定和启动参数，**不会调用模型或启动仿真**。例如，RoboICL 默认使用专家示范、anchor 历史选择和模型动作块执行。

### 2. 准备资源并运行

按[环境指南](environment/README.md)安装所选 benchmark、任务资产和模型服务，并检查对应方法的 `settings.yaml` 与 `runtime.yaml`。RoboICL 的 1-shot 运行还需要匹配任务的专家轨迹；VLA/WAM 方法需要匹配机器人和动作空间的模型权重。

准备完成后运行：

```bash
python -m openrsi methods run robo_icl
```

当前包含 RoboDojo、RoboCasa、RoboTwin、LIBERO 与 LIBERO-PRO 的接入，以及 LLM/VLM、Pi0.5、OpenWAM 等模型接口。环境接口与控制约定见[Benchmark 指南](openrsi/integrations/benchmarks/README.md)，服务连接方式见[服务指南](openrsi/runtime/services/README.md)。

### 3. 打开实验界面

```bash
python -m openrsi ui runs
```

浏览器打开 <http://127.0.0.1:8765>，选择实验查看记录。界面随新记录更新，也可查看已经结束的运行。

## 构建自己的方法

从一个参考方法复制可编辑的配置：

```bash
python -m openrsi methods create my_method --from robo_icl
python -m openrsi methods run my_method --dry-run
```

生成的 `openrsi/methods/my_method/` 中，主要修改位置是：

| 文件 | 修改内容 |
| --- | --- |
| `settings.yaml` | 组件选择、职责绑定、方法参数与执行预算 |
| `runtime.yaml` | 模型服务、运行环境和资源路径 |
| `prompts/*.md` | 角色指令、工具说明与记忆呈现方式 |
| 可选的 Python 扩展 | 已有配置不能表达的方法机制，通过工厂或接口接入 |

实验配置也可以继承参考方法，只写差异。例如，[此配置](openrsi/methods/examples/context_anchors.yaml)将 RoboICL 的在线历史容量改为六个 anchor，保留 1-shot 专家示范：

```yaml
schema_version: 3
extends: ../robo_icl/settings.yaml
components:
  history:
    memory:
      count: 6
      retain_latest: true
  policy:
    execution:
      shots: 1
      memory_capacity: 6
```

```bash
python -m openrsi methods run \
  --config openrsi/methods/examples/context_anchors.yaml --dry-run
```

未填写的项继承原配置，`null` 删除继承项。这里改变的是提供给模型的历史，完整交互记录仍然保留。更多示例包括[保留／跳过指定记忆](openrsi/methods/examples/context_indices.yaml)、[模型管理上下文](openrsi/methods/examples/context_agent_managed.yaml)、[监督阈值](openrsi/methods/examples/evaluation_supervision.yaml)与[探索后冻结知识](openrsi/methods/examples/learning_exploration.yaml)。扩展方式见[方法指南](openrsi/methods/README.md)。

## 检查实验过程

![OpenRSI 实验界面：多相机观测、模型交互、策略调用、环境反馈与运行事件](docs/assets/experiment-recording/ui-overview.png)

界面按 **LLM / Policy / Benchmark / Runtime** 展示调用和证据，可以沿一次决策检查：

- **模型看到了什么：** 实际 Prompt、被选入的历史、专家示范和图像附件。
- **机器人执行了什么：** 生成的代码或动作、工具回执、请求步数与实际执行步数，以及观测和保存的视频。
- **结果与成本是什么：** 环境评分、结束原因、模型调用和 token 用量。程序正常结束与任务成功分别记录。

例如，检查 RoboICL 的 1-shot 实验时，可以先确认专家轨迹确实进入了模型输入，再与相同设置的 zero-shot 实验比较任务结果。专家示范被使用和任务效果得到改善，需要分别验证。

上图为已有运行的界面示例；具体机制与效果以各次实验记录为准。记录格式见[Recording](openrsi/runtime/RECORDING.md)，界面操作见[UI 指南](openrsi/ui/README.md)。日志还可按有效交互导出模型对话、机器人轨迹和策略委托指令数据，见[数据导出](openrsi/runtime/DATASETS.md)。

## 文档

| 目的 | 入口 |
| --- | --- |
| 安装环境、准备资产与服务 | [环境](environment/README.md) · [服务](openrsi/runtime/services/README.md) |
| 理解系统设计、编写方法 | [架构](openrsi/README.md) · [功能组合](docs/functional-composition.md) · [方法与示例](openrsi/methods/README.md) |
| 探索、经验提炼与独立测试 | [研究流程](docs/research-workflows.md) · [Learning](openrsi/learning/README.md) |
| 理解输入、执行反馈与结果 | [检查实验](docs/experiment-inspection.md) · [记录格式](openrsi/runtime/RECORDING.md) |
| 开发与贡献 | [开发规范](CONTRIBUTING.md) · [完整文档索引](docs/README.md) |

## 来源与许可

参考方法、模型、benchmark 及迁入代码的来源和许可证保留在 [licenses/](licenses)，文件级映射见[集成来源索引](licenses/integration-sources.json)。使用相关组件时请遵循对应许可证并保留版权及 NOTICE。
