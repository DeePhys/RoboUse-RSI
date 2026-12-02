<h1 align="center">RoboUse-RSI</h1>
<p align="center"><strong>面向具身递归自我改进的可组合基础设施</strong><br>
Composable Infrastructure for Embodied Recursive Self-Improvement</p>

<p align="center">
  <a href="#快速开始">快速开始</a> ·
  <a href="docs/README.md">文档</a> ·
  <a href="#参考方法">参考方法</a> ·
  <a href="#实验示例">演示与评测</a> ·
  <a href="website/README.md">本地项目主页</a>
</p>
<p align="center">在线主页（待发布） · 论文（待发布） · Hugging Face（待补充） · ModelScope（待补充）</p>

具身 RSI 方法各自组织决策、执行和反馈，使记忆、监督和学习机制难以跨方法复用。RoboUse-RSI 将具身 RSI 方法的**工作流与功能组件解耦**，让研究者沿用同一模型与环境，在相同任务和预算下比较不同机制的效果与成本。

![RoboUse-RSI 总览：中央是统一的 Harness，两侧展示上下文检索、策略执行、监督和学习机制](website/static/assets/robouse-rsi-framework.webp)

## 快速开始

**运行自己的第一条轨迹。** 下面的配置用 RoboICL 在 RoboDojo 的 `align_blocks` 上运行一个 zero-shot 回合。模型直接生成动作，无需专家示范或 VLA 权重。示例把控制预算设为 10 步，方便先检查模型是否给出动作、仿真是否执行，以及回放是否记录了结果。

<details>
<summary>首次安装与场景准备（Linux、NVIDIA RTX GPU）</summary>

准备 Python 3.10+、Git、uv、兼容 Isaac Sim 5.1 的驱动，以及已登录且可使用所选视觉模型的 Codex CLI。在源码根目录执行：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[runtime]'
bash environment/install.sh --env robodojo
robouse-rsi assets robodojo --task align_blocks
```

若已接受 NVIDIA Omniverse 许可，在启动仿真的终端设置 `export OMNI_KIT_ACCEPT_EULA=YES`。模型调用使用当前 Codex 账户的额度。已有 RoboDojo 环境可直接指定仿真解释器。[环境准备](environment/README.md)

</details>

在已激活的环境中运行：

```bash
robouse-rsi launch --config robouse_rsi/recipes/launch/roboicl_quickstart.yaml
robouse-rsi ui ./runs/quickstart
```

终端输出 `scored:` 和运行目录时，RoboDojo 已完成评分。打开 `http://127.0.0.1:8765` 查看新回合的观测、动作回执和任务结果。需要完整任务预算时，删除启动配置中的 `max_steps`。模型可用 `--set model=模型名` 切换。[启动配置](robouse_rsi/recipes/launch/roboicl_quickstart.yaml) · [RoboICL 设置](robouse_rsi/methods/robo_icl/README.md)

**直接看一次实验。** 在源码根目录运行下面一条命令，打开 `http://127.0.0.1:8092/ui/`。选中 HexaShell 的 *Pick Up Scissors*，沿时间线可以看到模型生成的代码、工具返回的结果，以及机器人拾起剪刀时的相机画面。三个回放均随仓库提供，只需 Python 3。

```bash
python3 -m http.server 8092 --bind 127.0.0.1 --directory website/static
```

## 项目动态

- 已集成 **8 种参考方法**，支持 **RoboDojo、RoboTwin 2.0、LIBERO-PRO 和 RoboCasa365** 四个评测基准。各方法的可用任务、工具及外部资产见方法页。[参考方法](#参考方法) · [基准接入](robouse_rsi/integrations/benchmarks/README.md)
- 内置轨迹查看器提供折衣服、拾取剪刀和准备咖啡三个回放，可对照相机观测、组件调用及环境评分。[浏览演示](website/README.md)

后续版本将继续接入新的具身 RSI 方法和评测基准。

## 参考方法

| 主要交互方式 | 方法 | 可比较的机制 |
| --- | --- | --- |
| 模型直接生成动作 | [RoboProbe](robouse_rsi/methods/robo_probe/README.md)、[RoboICL](robouse_rsi/methods/robo_icl/README.md) | 控制目标、专家示范和历史选择 |
| 生成并执行控制代码 | [PyRUA-Lean](robouse_rsi/methods/pyrua_lean/README.md)、[HexaShell](robouse_rsi/methods/hexa_shell/README.md)、[EmbodiedEVO](robouse_rsi/methods/embodied_evo/README.md) | 代码执行反馈、机器人 API、探索中积累的技能 |
| 调用原语、工具或策略 | [HarnessVLA](robouse_rsi/methods/harness_vla/README.md)、[EMERGE-Policy](robouse_rsi/methods/emerge_policy/README.md) | 经验引导的原语组合、计划验证与恢复 |
| 策略执行期间进行监督 | [Spotter](robouse_rsi/methods/spotter/README.md) | 失败筛查与确认、接管与交回控制 |

## 架构与方法开发

Harness 提供五类可组合组件。**Agent** 根据任务与反馈做决策，**Context** 提供历史、示范或已有技能，**Execution** 执行动作、代码或策略，**Evaluation** 验证结果并识别失败，**Learning** 从交互中提炼或修订技能。工作流决定这些组件何时协作，例如在执行期间监控失败，或在探索结束后更新知识。

![RoboUse-RSI 系统架构：方法配置定义工作流、运行器和组件，底层服务连接模型与环境并记录交互](website/static/assets/robouse-rsi-architecture.webp)

每种参考方法都有三份配置。修改工作流、提示词或模型服务时，可以直接定位到相应文件。

| 配置文件 | 控制内容 |
| --- | --- |
| `settings.yaml` | 定义任务与工作流，选择 Runner，将职责绑定到具体组件 |
| `components.yaml` | 定义组件实现、提示词和算法参数，例如示范数量与历史选择规则 |
| `runtime.yaml` | 配置执行后端及其使用的服务、连接和资源 |

执行时，**Orchestration** 根据任务状态和反馈决定下一步，**Runner** 准备输入、调用组件并返回结果。各方法共用模型与环境接口。运行日志可用于定位决策、动作和失败环节，大模型对话与机器人轨迹还可分别导出为 ShareGPT 和 LeRobot v3 训练数据。[代码架构](robouse_rsi/README.md) · [数据导出](robouse_rsi/runtime/DATASETS.md)

在可编辑安装的源码中运行 `robouse-rsi methods create my_method --from robo_icl`，即可基于 RoboICL 创建自己的方法。只比较一个实验变量时，也可以继承参考配置并覆盖对应字段。[方法开发](robouse_rsi/methods/README.md) · [模型接入](robouse_rsi/integrations/models/README.md)

## 实验示例

**一条专家示范会怎样影响折衣服？** 在 RoboDojo 的 `fold_clothes` 任务上，RoboICL 的 zero-shot 和 one-shot 使用相同的模型、历史选择规则、动作执行流程与测试布局。one-shot 额外获得一条专家轨迹。下方视频并排展示一次 zero-shot 失败、专家示范和一次 one-shot 成功的过程。研究者可在实验回放中核对示范是否进入模型输入，并查看每次调用的耗时与 Token 用量。

[![RoboICL 折衣服对照视频预览：无示范、专家轨迹与单示范](website/static/assets/robouse-rsi-icl-demo-poster.webp)](website/static/assets/robouse-rsi-icl-demo.mp4)

在已汇总的 RoboDojo Generalization 子集上，每项任务评测 25 回合。

| 方法 | 任务数 | 成功回合／总回合 | 成功率 | 平均模型 API 费用（估算） |
| --- | ---: | ---: | ---: | ---: |
| HarnessVLA | 7 | 91/175 | 52.0% | 3.60 美元/回合 |

## 开发文档

| 目录 | 内容 |
| --- | --- |
| [robouse_rsi/](robouse_rsi/README.md) | 参考方法、运行框架、服务适配和实验轨迹查看器 |
| [website/](website/README.md) | 可独立部署的项目主页、榜单和演示回放 |
| [assets/](assets/) | 模型与场景的准备工具、资产版本和校验清单 |
| [environment/](environment/README.md) | 环境依赖、仿真安装脚本和本机服务配置 |

更多使用说明见[文档索引](docs/README.md)。

## 社区与引用

欢迎提交新的具身 RSI 方法、算法组件和评测任务。贡献参考实现时，请注明上游版本、运行依赖与移植范围。[贡献指南](CONTRIBUTING.md)

**论文与引用**　技术报告及 BibTeX 待发布。

项目自有代码采用 Apache License 2.0。各方法页列有原论文、上游实现及移植范围，使用相关方法时请同时引用原工作。[LICENSE](LICENSE) · [NOTICE](NOTICE) · [第三方许可](THIRD_PARTY_NOTICES.md) · [来源记录](docs/provenance/README.md)
