# Context：模型输入组织

`context` 把已选择的观测、记忆、能力描述和指令组织成模型可读的输入。它不读取记忆源文件、不检索历史、不加载模型、不执行动作，也不调用模型 API。

```text
integrations      → 当前观测、模型适配后的输入
memory           → 已选择的历史、已校验的参考示例
config           → 指令模板、图像规格、展示设置
                         ↓
                      context
                         ↓
                  agent → 注入的服务 → 模型请求
```

## 与流程中的 context 区分

本模块的上下文是模型输入数据。`methods` 的 `run(context)` 参数则是 子系统运行器提供的执行接口，可以调用 `decide()`、`execute()` 等操作；它不是 `ModelContext`，也不会作为提示直接发给 LLM。流程安排何时决策，Runtime 获取观测和记忆，最后由本模块组织输入。见 [方法调用关系](../../orchestration/workflows/README.md#流程如何运行)。

## 文件职责

| 文件 | 职责 |
| --- | --- |
| `types.py`、`strategies.py` | `ContextRequest → ModelContext`；组织当前观测或普通 ICL 上下文。历史选取及 anchor/gap 策略仍属于 memory。 |
| `decision.py` | 根据可用工具与决策规则构建指令、图片附件和输出 schema。 |
| `orchestration/supervision/context.py`（子系统外） | 为筛查、判定、干预后复查组织证据；执行者描述由调用方传入，风险阈值使用 runtime 的实际值。当前 repair schema 对应双臂 nudge/rotate/gripper 能力。 |
| `reference_messages.py` | 把 memory 已准备好的参考记录渲染成观测、工具调用、执行回执、结果观测和 gap。 |
| `observation_images.py`、`camera_prompt.py` | 摄像头附件的顺序、说明、校准矩阵呈现。 |
| `image_budget.py` | 估算与检查上下文图片数量预算。 |
| `cache.py` | 返回稳定文本的缓存边界位置，不修改历史，不写供应商缓存字段。 |
| `telemetry.py`、`robocasa_telemetry.py` | 按观测格式排版遥测表格及传入的检测结果；不运行检测、不读取环境变量。 |
| `screening.py`、`diagnosis.py` | 组织注入模型的风险筛查与失败原因诊断输入，不连接服务。 |
| `experience.py`、`examples.py`、`annotation.py`、`attempts.py` | 渲染已加载的经验、示例、标注任务及失败尝试，不读取记忆文件、不检索、不连接服务。 |
| `posthoc.py` | 为已保存轨迹组织事后评审输入。 |

## 与相邻模块的边界

- **memory / integrations**：记忆组件负责选择历史；`integrations/benchmarks/references/robodojo/reference_prepare.py` 负责 RoboDojo 源数据校验、结果帧读取、动作转换及回执准备；渲染前完成这些操作。context 不主动回读文件。`ICLContextStrategy` 的事件标志是上下文元数据，不执行记忆筛选。
- **模型适配**：`integrations/models/observation.py` 把规范观测转为 policy 输入。
- **utils**：`utils/image/processing.py` 提供参数化的 JPEG 编解码、缩略图与拼图；`utils/image/calibration.py` 校验相机矩阵。
- **config**：`defaults/context.json` 保存监督提示和遥测展示默认值；`image_profiles.py` 定义图像规格；`control/supervision.py` 提供提示、判定校验和执行预算共同使用的 repair 约束。
- **detection / runtime**：runtime 选取遥测窗口并调用 detection，把检测结果显式传给 renderer；筛查结果由 detection 校验，修复计划由 intervention 校验。
- **模型协议适配**：`integrations.providers.responses_protocol.to_wire_payload()` 在请求副本上把 `cache_boundaries` 编码成供应商字段，不污染记忆或可复用上下文。

## 输入契约

`ModelContext` 是带观测、示例和交互历史的语义上下文，不是 HTTP 请求。决策、监督和事后评审构建器统一返回 `core.model_input.GenerationInput`（`prompt / images / schema`）；模型选择、密钥和推理强度属于服务配置。

已有工具调用式 ICL 保留有顺序的观测／调用／回执消息结构，不把它压成单个文本提示。其 API 编码由 integrations 接管。`integrations.providers.judge_contracts.SessionInput` 用于已有单图会话服务，显式携带续接句柄，和无状态结构化生成分开定义。

## 迁移

删除了没有调用方的 `history.py`。模型观测转换现位于 `integrations/models/observation.py`，原 `judge.py` 的输入类型为 `integrations.providers.judge_contracts.SessionInput`；两个缓存边界文件合并成 `cache.py`。仓库调用方已同步更新，不保留旧 Python 导入转发层，CLI 命令不受影响。
