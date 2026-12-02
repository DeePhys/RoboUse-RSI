# RoboProbe：模型直接生成控制目标

**论文：** [arXiv:2609.24170](https://arxiv.org/abs/2609.24170) · **原始代码：** [RoboProbe/RoboProbe](https://github.com/RoboProbe/RoboProbe) · **许可与适配：** [来源说明](#来源与实现范围)

`robo_probe` 让视觉语言模型根据观测和执行反馈生成关节或末端目标。共享运动控制器完成校验、路径规划与实际执行，再把到达、拒绝或错误信息交给模型。默认使用末端目标模式。

## 准备与运行

准备 RoboDojo、任务资产、支持的仿真解释器和模型服务。HTTP 模型调用还需要在实际调用模型的解释器中安装 motion 可选依赖；Codex 接入使用本机登录的命令行服务。

```bash
python -m pip install -e '.[runtime,motion]'
robouse-rsi methods run robo_probe --dry-run
robouse-rsi methods run robo_probe
```

模型与仿真部署见[环境指南](../../../environment/README.md)。HTTP 使用 `L3_INSPECT_BASE_URL`、`L3_INSPECT_API_KEY_ENV` 等设置；Codex 使用 `L3_INSPECT_TRANSPORT=codex`。密钥通过所指向的环境变量提供，不写入方法配置。

## 修改配置

| 内容 | 位置 |
| --- | --- |
| `eef` / `joint`、资产和输出目录 | [settings.yaml](settings.yaml) 的 `runner.mode/data_root/output` |
| 任务、评估维度、布局列表 | [runtime.yaml](runtime.yaml) 的 `tasks[].name/dimension/layouts` |
| 保留／跳过历史、保留最新交互 | [components.yaml](components.yaml) 的 `components.history.memory.keep/skip/retain_latest` |
| 关节／末端策略实现 | `components.policy.execution.policy_factories` |
| Prompt 文档 | `components.policy.execution.prompt_files` |

例如，保留索引 0、3、6 并排除 3 后，剩余候选为 0 和 6；是否补入最近一条交互取决于 `retain_latest`。该选择器按交互索引工作；RoboICL anchor 按物理控制区间工作，两者接口不同。

若需直接设置短测预算，可使用底层入口：

```bash
robouse-rsi evaluate motion --mode eef --data-root data/robodojo --output runs/motion-example --max-steps 20 --dry-run
```

检查预览后去掉 `--dry-run` 执行。`--sim-python` 可显式选择仿真解释器，完整任务列表由 `--manifest` 提供。

## 修改 Prompt 与控制逻辑

[prompts/eef.md](prompts/eef.md) 和 [prompts/joint.md](prompts/joint.md) 是主指令；[prompts/render.py](prompts/render.py) 组装模型输入，[prompts/recipes.py](prompts/recipes.py) 按任务读取 [prompts/tasks/](prompts/tasks/) 中的说明。关节控制可调用的工具及参数范围在 [policy/tool_schema.py](policy/tool_schema.py) 中定义。

[policy/eef.py](policy/eef.py) 与 [policy/joint.py](policy/joint.py) 定义目标生成协议，[memory.py](memory.py) 定义方法的历史选择。运动目标编译在 `robotics/motion/`，宿主和真实执行在 `runtime/hosts/motion/`。修改模型选择目标的方式放在方法中，修改机器人可达性与控制约束放在对应公共模块。

## 执行和记录

关节目标经过插值，末端目标经过位姿转换、路径规划、重采样与双臂同步。它们与 RoboICL 的逐步末端增量控制不同，实验中应明确动作表示。

近期图像窗口可以省略早期普通观测图片，同时保留文本和工具回执。拒绝动作保存原因，但不生成未发生的机器人控制帧。结束原因、实际步数和原生评分分别保存。

```bash
robouse-rsi ui
```

在查看器的阶段事件中选择一次模型调用，先读它生成的控制目标，再查看规划是否接受该目标、机械臂到达的位置以及下一帧观测。整个回合的结果取自环境的原生评分。

[来源与修改说明](../../../THIRD_PARTY_NOTICES.md#roboprobe) · [Memory](../../context/README.md) · [方法扩展](../README.md)

## 来源与实现范围

| 项目 | 说明 |
| --- | --- |
| 参考版本 | [`3c0bc68383a7`](https://github.com/RoboProbe/RoboProbe/tree/3c0bc68383a75bf3fa2d7bfc5ab1d1241c7e171e) |
| RoboUse-RSI 实现 | 迁入并适配控制目标、运动规划、观测上下文和反馈逻辑，使用共享服务、记录与 UI；不保留上游专用 transcript 系统 |
| 许可 | [Apache-2.0](../../../LICENSE) · [第三方归属](../../../THIRD_PARTY_NOTICES.md#roboprobe) · [上游通知](../../../NOTICE) · [适配说明](../../../docs/provenance/integration-sources.json) |

发表结果时请引用 RoboProbe，并注明任务布局和动作表示，便于读者与原论文的设置比较。

[历史选择](memory.py) 定义保留哪些交互，以及限制图像窗口时需保留哪些示范帧和观察帧。窗口只影响送给模型的消息副本。
