# RoboICL：专家示范与交互记忆

**论文：** [arXiv:2609.34261](https://arxiv.org/abs/2609.34261) · **原始代码：** [Mosi-AI/RoboICL](https://github.com/Mosi-AI/RoboICL) · **许可与适配：** [来源说明](#来源与实现范围)

`robo_icl` 让模型从专家轨迹、选中的在线历史和当前观测中生成动作块。一次模型调用同时完成局部规划与动作生成；程序负责选择记忆、校验动作和执行。默认配置为 1-shot，不要求生成 Skill/Lesson 或更新模型参数。

## 准备与运行

需要 RoboDojo、匹配的仿真环境、可用的视觉语言模型服务，以及动作协议一致的专家轨迹。先按[环境指南](../../../environment/README.md)准备资源，再从仓库根目录运行：

```bash
robouse-rsi methods run robo_icl --dry-run
robouse-rsi methods run robo_icl
robouse-rsi ui
```

预览只检查配置。默认任务为 `align_blocks`；运行其他任务时同时检查示范来源、相机信息、动作长度和任务配置，不能直接拼入不同控制协议的示范。

## 修改配置

| 修改内容 | [components.yaml](components.yaml) 中的位置（另注除外） |
| --- | --- |
| 任务、种子与布局 | [settings.yaml](settings.yaml) 的 `environment.task/seed/layout` |
| zero-shot / 1-shot | `components.policy.execution.shots`，当前支持 0 或 1 |
| 专家轨迹目录 | `components.policy.execution.reference`；没有内置 bundle 时显式指定 |
| anchor 参数 | `components.history.memory.count/retain_latest` |
| 策略历史容量 | `components.policy.execution.memory_capacity`，与选择器容量一致 |
| 每次生成的动作长度 | `components.policy.execution.action_horizon` |
| 模型服务与推理档位 | `components.policy.execution.provider/reasoning_effort` |
| 控制和记忆 Prompt | `components.policy.execution.prompt_files` |

[runtime.yaml](runtime.yaml) 指定底层启动入口。方法复制、配置继承和额外预算的设置见[方法指南](../README.md)。

## 一轮发生什么

```text
固定任务与专家示范 + 选中的历史 / GAP + 当前观测
  → 模型生成动作块
  → 执行器校验并执行有效前缀
  → 实际步数、拒绝原因和新观测进入完整记忆
  → 选择下一轮上下文
```

anchor 按实际控制区间保留整段交互，最新片段可单独保留；被省略区间用 GAP 描述，原始档案不变。固定专家示范与在线历史分别组织。

## 修改 Prompt 或算法

- [prompts/controller.md](prompts/controller.md)：控制指令。
- [prompts/memory.md](prompts/memory.md)：如何解释示范、历史和 GAP。
- [memory.py](memory.py)：`schedule()` / `build()` 实现方法特有的 anchor 选择。
- [policy.py](policy.py)：`create_memory()`、`prepare_context()`、`_request_inputs()` 接入记忆、示范与请求；`_tools()`、`_convert_tensor()` 定义动作协议。
- [prompt_rendering.py](prompt_rendering.py)：选择模板并插入公共执行契约。

共享动作对话在 `execution/policies/action_dialogue.py`，模型请求在 `model_session.py` / `requests.py`，示范校验在 `integrations/benchmarks/references/robodojo/`。自定义选择器无需复制服务、重试、执行预算或记录实现。

## 查看结果与比较

在查看器中展开模型输入，核对专家图片和历史片段，再对照环境回执中的实际控制步与评分。预测动作数不一定等于执行动作数，控制器可能拒绝或截断动作块。

比较 1-shot 与 zero-shot 时固定任务、seed、layout、模型、工具和预算，只改变示范设置。示范进入模型输入与示范改善任务表现是两个问题，应分别检查。当前配置不默认启用动作后缀的门控复用；不要将普通动作块执行称为 reuse gate。

[方法扩展](../README.md) · [记录格式](../../runtime/RECORDING.md)

## 来源与实现范围

| 项目 | 说明 |
| --- | --- |
| 参考版本 | [`17b379a6deea`](https://github.com/Mosi-AI/RoboICL/tree/17b379a6deea33f71bd31e05bd60d1daf627acfb) |
| RoboUse-RSI 实现 | 适配专家上下文、anchor/GAP 历史选择及动作生成协议；使用共享记忆、模型服务和 benchmark 接口，不在运行时导入 RoboICL |
| 许可 | [MIT](../../../licenses/RoboICL-MIT.txt)；`policy.py`、`memory.py` 保留来源版本与适配声明 |

使用本方法开展研究时请引用原工作。专家轨迹需另行准备，接入不代表已复现论文全部实验条件或成绩。
