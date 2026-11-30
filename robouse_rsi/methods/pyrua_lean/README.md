# PyRUA-Lean：持久 Python 控制

**论文：** [arXiv:2610.01939](https://arxiv.org/abs/2610.01939) · **原始代码：** [DAGroup-PKU/PyRUA-Lean](https://github.com/DAGroup-PKU/PyRUA-Lean) · **许可与适配：** [来源说明](#来源与实现范围)

已测原版 PyRUA-Lean 的 RoboDojo 与 RoboCasa365 复现入口见
[固定版本基线](../../../docs/reference-baselines.md)。本页介绍合并版的公共组件实现。

`pyrua_lean` 使用 next-cell loop：模型提交一段 Python，执行器返回输出、异常和显式请求的图片，模型再决定下一段代码。Python 变量与函数跨 cell 保留；观察、控制、检查和局部重试可以在一个 cell 内完成。

## 准备与运行

需要 RoboDojo、匹配的 Isaac Sim 环境、独立的代码策略解释器、SAM3 权重，以及支持图像与工具调用的模型服务。默认直控不需要 VLA 权重。

先按[环境指南](../../../environment/README.md)准备仿真。策略解释器需要 `runtime,pyrualean` 可选依赖及匹配的 PyTorch / SAM3；固定模型源码见[模型清单](../../../environment/sources/model-sources.json)。

```bash
robouse-rsi methods run pyrua_lean --dry-run
robouse-rsi methods run pyrua_lean
```

[runtime.yaml](runtime.yaml) 中填写 `policy_python`、`sam3_checkpoint`、模型端点和密钥环境变量名。可选择 `model_transport: codex` 使用已登录的本机服务，或 HTTP 模型接口。解释器与 SAM3 相对路径按配置位置解析；密钥值不写入文件。

底层入口提供启动检查和任务覆盖：

```bash
robouse-rsi pyrualean --check
robouse-rsi pyrualean --task general_pickup --capture-only --sim-python .venvs/robodojo/bin/python --data-root data/robodojo
```

`--check` 检查导入；`--capture-only` 启动仿真采集初始观测，不调用决策模型。两者不能代替完整任务执行。

## 修改方法

| 内容 | [components.yaml](components.yaml) 中的位置（另注除外） |
| --- | --- |
| 外层进程协调流程 | [settings.yaml](settings.yaml) 中的 `components.loop.workflow` |
| Prompt | `components.coder.execution.prompt_file` |
| HTTP 输出 token 限额 | `components.coder.execution.max_tokens` |
| cell 轮次和墙钟预算 | `components.code_policy.execution.max_turns/max_wall_seconds` |

[prompts/controller.md](prompts/controller.md) 使用 `{{execution}}`、`{{api}}`、`{{knowledge}}`、`{{task}}` 插入执行契约、机器人接口、说明和任务。自定义指导写在模板中，不复制公共 API 的签名与数值约束。

`execution/code/dialogue/` 管代码交互，`execution/code/primitives/` 提供原语，`execution/code/native/` 协调独立策略进程与仿真主线程。模型生成代码仍属于模型决策；Python 执行器负责执行和预算。

## 反馈与图片

模型通过 `python` 提交代码，通过 `finish` 停止尝试。代码中的 `print(...)` 形成文本反馈，`robo.show(...)` 请求图片。完整内部控制 trace 保存为实验记录，不会自动把每个仿真帧发送给模型。

一次 cell 可以执行多个控制步，也可能仅查询状态。执行中报错不会撤销已发生的动作；回执记录实际控制步和错误。观测使用公开 RGB、机器人本体状态和任务说明，不向该方法提供隐藏物体位置或评分。

## 可选 VLA 委托

配置策略服务后，模型代码可调用：

```python
result = robo.pi0_pick(max_chunks=2)
print(result)
robo.show("cam_head")
```

省略 `prompt` 时沿用原任务指令；显式 `prompt` 可以委托子任务。该调用有独立的 chunk/step 预算，返回后由模型检查结果，抓取停止启发式不等于任务成功。

```bash
robouse-rsi launch --config robouse_rsi/recipes/launch/pyrualean_policy_robodojo.yaml --dry-run
```

此示例还需 Pi0.5 权重和策略服务。默认 no-VLA 设置与开启委托的设置应分开报告。

## 查看与范围

`robouse-rsi ui` 可按 cell 查看代码、标准输出、异常、图片和真实控制区间，并关联到对应模型请求。模型自述 `finish` 不覆盖 benchmark 判定。

本实现覆盖 RoboDojo 在线 cells 流程，不包含离线候选程序自进化或 Coder 训练。Python 导入与 builtin 限制也不是运行恶意代码的安全隔离保证。

[来源与许可](../../../THIRD_PARTY_NOTICES.md#pyrua-lean) · [记录格式](../../runtime/RECORDING.md)

## 来源与实现范围

| 项目 | 说明 |
| --- | --- |
| 参考版本 | [`a8ed9fab9084`](https://github.com/DAGroup-PKU/PyRUA-Lean/tree/a8ed9fab9084c971d684136faf6d21e1afabd5b0) |
| RoboUse-RSI 实现 | 迁入并适配在线 cells、RoboDojo RGB 原语及可选策略委托；不包含 PyRUA-RSI 离线自进化或 Coder 训练 |
| 许可 | [Apache-2.0](../../../LICENSE) · [NOTICE 与修改说明](../../../THIRD_PARTY_NOTICES.md#pyrua-lean)，包括适用的 RPent 派生归属 |

使用本方法开展研究时请引用原工作。在线 Lean、离线固定程序与训练后的 Coder 是不同实验条件，分别报告。
