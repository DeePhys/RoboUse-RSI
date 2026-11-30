# RoboUse-RSI

RoboUse-RSI 是面向具身 Agent 与递归自我改进的可组合基础设施。研究者可以在同一任务上运行不同方法，也可以固定模型、环境和预算，只替换历史选择、动作生成或监督机制，再比较任务成功率、执行时间和模型调用成本。

## 快速开始

在源码目录中使用 Python 3.10 或更高版本安装。下面的命令列出参考方法，并预览 RoboICL 的任务、组件和执行参数。这一步可以在没有仿真器或模型权重的机器上完成。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[runtime]'
robouse-rsi methods list
robouse-rsi methods run robo_icl --dry-run
```

实际运行前，按所选方法准备模型服务、仿真环境和任务资产。例如，RoboICL 默认在 `align_blocks` 上使用一条专家轨迹，需提供与该任务匹配的示范。实验数据、模型权重和测试资源放在仓库外。可用 `ROBOUSE_RSI_ASSETS` 指定资源根目录，源码安装也会查找与仓库并列的 `RoboUse-RSI-assets/`。[环境准备](environment/README.md) · [RoboICL 设置](robouse_rsi/methods/robo_icl/README.md)

```bash
robouse-rsi methods run robo_icl
robouse-rsi ui
```

打开 `http://127.0.0.1:8765`，选择回合后即可沿时间线对照相机观测、模型输入、动作回执和环境评分。查看已有实验时，也可以直接将运行目录传给 `robouse-rsi ui`。[轨迹查看器](robouse_rsi/ui/README.md)

运行 `robouse-rsi website` 可在 `http://127.0.0.1:8092/` 查看项目主页、评测榜单和三条内置轨迹。轨迹查看器右上角的 **Demo replay** 也能打开同一组回放。[网站与展示数据](website/README.md)

## 参考方法

| 主要交互方式 | 已集成的方法 | 可以研究的差异 |
| --- | --- | --- |
| 模型直接生成动作 | [RoboProbe](robouse_rsi/methods/robo_probe/README.md)、[RoboICL](robouse_rsi/methods/robo_icl/README.md) | 控制目标、专家示范和历史选择 |
| 生成并执行控制代码 | [PyRUA-Lean](robouse_rsi/methods/pyrua_lean/README.md)、[HexaShell](robouse_rsi/methods/hexa_shell/README.md)、[EmbodiedEVO](robouse_rsi/methods/embodied_evo/README.md) | 代码反馈、机器人 API、探索后积累的知识 |
| 调用原语、工具或策略 | [HarnessVLA](robouse_rsi/methods/harness_vla/README.md)、[EMERGE-Policy](robouse_rsi/methods/emerge_policy/README.md) | 经验引导的原语组合、计划验证与恢复 |
| 执行中监督策略 | [Spotter](robouse_rsi/methods/spotter/README.md) | 风险筛查、失败确认、接管与交回 |

策略服务支持 Pi0.5、OpenWAM 等模型；适配时需核对观测、动作表示和控制频率。[模型接入](robouse_rsi/integrations/models/README.md)

项目提供 RoboDojo、RoboCasa、RoboTwin、LIBERO 和 LIBERO-PRO 的适配入口。每种方法可用的任务取决于它需要的观测、动作空间、工具和外部资产。[基准接入](robouse_rsi/integrations/benchmarks/README.md) · [固定版本复现](docs/reference-baselines.md)

## 构建自己的方法

在可编辑安装的源码中运行 `robouse-rsi methods create my_method --from robo_icl`。在 `settings.yaml` 中定义工作流与职责绑定，在 `components.yaml` 中选择算法组件、提示词与预算，在 `runtime.yaml` 中配置后端服务和资源。也可以继承现有方法，仅覆盖一个实验变量。[方法开发](robouse_rsi/methods/README.md) · [配置目录](robouse_rsi/config/README.md) · [代码架构](robouse_rsi/README.md)

## 仓库目录

| 目录 | 维护内容 |
| --- | --- |
| [robouse_rsi/](robouse_rsi/README.md) | 方法、运行框架、服务适配和真实实验的轨迹查看器 |
| [website/](website/README.md) | 可独立部署的项目主页、榜单、展示媒体和演示回放 |
| [assets/manifests/](assets/manifests/) | 下载模型和任务资产所需的来源、版本与校验清单 |
| [environment/](environment/README.md) | 安装脚本、环境依赖、仿真版本和本机服务配置 |

## 文档与许可

[文档索引](docs/README.md) · [运行记录](robouse_rsi/runtime/RECORDING.md) · [训练数据](robouse_rsi/runtime/DATASETS.md) · [贡献指南](CONTRIBUTING.md)

自有代码采用 Apache License 2.0。感谢参考方法、模型和基准的原作者。各方法页列有原论文、上游实现和移植范围，使用相关方法时请同时引用原工作。[LICENSE](LICENSE) · [NOTICE](NOTICE) · [第三方许可](THIRD_PARTY_NOTICES.md) · [来源记录](docs/provenance/README.md)
