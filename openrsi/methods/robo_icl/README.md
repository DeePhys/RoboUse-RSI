# RoboICL

方法 ID：`robo_icl`。配置入口：[settings.yaml](settings.yaml)；部署配置：[runtime.yaml](runtime.yaml)。

本目录配置专家示范与 anchored interaction memory 的组件组合。`settings.yaml` 默认配置 1-shot；改其中的 `components.policy.execution.shots` 为 `0` 就是无示范对照。方法不要求提炼 Skill/Lesson，也不更新模型参数。

## 本方法的设置

实验参数集中在 [settings.yaml](settings.yaml)，服务连接和资源路径位于 [runtime.yaml](runtime.yaml)。`method.yaml` 只保存名称和简介。设置位于 `components.<名称>`，`roles` 绑定五类功能职责；公共接口通过 `defaults` 加载。完整结构见 [配置指南](../README.md)。

本方法的组件：`history`、`policy`。共享职责不会额外发起调用。

| 字段 | 作用 |
| --- | --- |
| `components.policy.execution.shots` | 专家轨迹数量，当前支持 0 或 1 |
| `components.policy.execution.reference` | 可选的已验证专家目录；没有内置 bundle 的任务需要显式填写 |
| `memory`（settings.yaml） | 选择器工厂与 anchor 参数；运行预算在 execution |
| `components.policy.execution.action_horizon` | 动作块长度，须与 1-shot 参考的协议匹配 |
| `environment.task/seed/layout` | 任务及对照条件 |

## 实现与扩展

本方法的主要扩展文件：

- `prompts/controller.md`、`prompts/memory.md`：控制策略与历史片段的解释。
- `prompt_rendering.py`：仅按配置选择片段并注入公共执行契约，不存放提示词正文。
- `memory.py`：选择固定 anchor、保留最近动作块；Gap 组装复用公共库。
- `policy.py`：配置专家示范、上下文选择、提示词和动作约束，继承公共 `ActionDialogue`。

模型通信、预算、重试、观测归档和执行反馈不在本目录实现。公共库承担这些功能：

| 公共组件 | 职责 |
| --- | --- |
| `execution/policies/action_dialogue.py` | 动作块决策循环、实际执行回执、完整历史存储 |
| `execution/policies/model_session.py`、`requests.py` | 模型请求、上下文预算、重试与用量统计 |
| `integrations/benchmarks/observations/action_dialogue.py` | RoboDojo 观测白名单和跟踪误差 |
| `integrations/benchmarks/references/robodojo/dialogue.py` | 专家轨迹读取、校验与固定上下文组装 |
| `runtime/recording/policy.py` | 实验记录与事件归档 |

复制本方法后，通常只需修改 `settings.yaml` 的组件设置或 `memory.py` 的 `schedule()` / `build()`。需要调整交互方式时，修改 `policy.py` 的对应接口：

| 接口 | 扩展内容 |
| --- | --- |
| `create_memory()` | 选择本轮会话使用的记忆组件 |
| `prepare_context()` | 组织固定的专家示范与任务上下文 |
| `_request_inputs()` | 选择本轮发送的历史，设置稳定上下文的缓存边界 |
| `_tools()`、`_convert_tensor()` | 定义动作格式，并校验、转换模型输出 |

记忆与策略工厂路径会自动指向复制后的目录；策略工厂在 `components.policy.execution.policy_factory` 中配置。`runtime/launch/icl.py` 负责启动环境和策略服务。

## 使用

```bash
python -m openrsi methods run robo_icl --dry-run
python -m openrsi methods run robo_icl
```

统一 dry-run 检查配置，不启动模型和环境。运行 1-shot 前必须准备任务对应的专家轨迹，不能把不同动作长度的示范直接拼入。比较时固定任务、seed、layout、模型和预算，检查记录中的示范来源与真正执行的动作。

创建自己的方法见 [示例](../example/README.md)；整体扩展边界见 [方法指南](../README.md)。

## 提示词和记忆

具体入口、可配置字段和输出格式见 [八种方法的代码核对](../../../docs/method-context-design.md)。这些入口按实际运行协议区分；不支持的组合不会自动降级。

## 提示词修改入口

`settings.yaml → components.policy.execution.prompt_files` 选择控制和记忆文档。修改 `prompts/controller.md` 调整方法指令，修改 `prompts/memory.md` 调整历史解释；动作格式、数值限制、IK 拒绝语义来自公共执行契约。不要在方法文档中重复硬编码这些数值。
