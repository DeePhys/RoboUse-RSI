# 方法配置与组件组合

`methods/` 保存可编辑的方案：选哪些组件、如何配置角色和工具、用什么预算及实验条件。八种参考方法的算法和执行机制由公共子系统提供，方法目录中不再保存策略实现、验证器、记忆算法或进程管理代码。

```bash
python -m openrsi methods list
python -m openrsi methods show roboicl
python -m openrsi methods create my_method
python -m openrsi agent --config openrsi/methods/my_method/settings.json --dry-run

# 从一种已有方案开始；保留该方案的执行入口和配置格式。
python -m openrsi methods create my_icl --from roboicl
python -m openrsi methods show my_icl
```

新目录默认只有 `settings.json`、`method.json`、`README.md` 和包标记 `__init__.py`。修改模型、记忆策略、工具、验证设置和预算不需要写 Python，也不需要修改全局注册表。`create --from` 复制的是配置预设，不复制算法实现。

## 八种方法如何组成

以下路径相对 `openrsi/`。表中列出已有组件，并不表示各方法可以无条件共享执行上下文。

| 方法 | 由方法设置选择的能力 | 公共实现 |
| --- | --- | --- |
| [RoboICL](roboicl/README.md) | 专家示范、full/anchored 历史、动作块与反馈 | `execution/policies/icl/`；`memory/trajectory.py`、`memory/context/`；`runtime/launch/icl.py` |
| [RoboProbe](roboprobe/README.md) | joint/eef 直接控制、图像历史、运动检查 | `execution/policies/motion/`；`robotics/motion/`；`runtime/hosts/motion/` |
| [PyRUA-Lean](pyrualean/README.md) | next-cell 对话、持久 Python、选择性反馈、可选 VLA | `orchestration/workflows/code_dialogue.py`；`execution/code/dialogue/`、`execution/code/native/` |
| [HexaShell](hexashell/README.md) | persistent cells、机器人 API、图像窗口、技能文本 | `orchestration/workflows/robot_cells.py`；`execution/code/cells/`、`execution/code/primitives/`；旧 shell 协议在 `execution/code/shell/` |
| [HarnessVLA](harness_vla/README.md) | 规划器、冻结 VLA、解析原语、任务经验 | `orchestration/workflows/agent.py`；`execution/policies/`、`execution/tools/`；`memory/storage/`、`memory/retrieval/` |
| [Spotter](spotter/README.md) | 窗口监督、筛查、确认、接管、修复后验证 | `orchestration/workflows/window_supervision.py`、`orchestration/supervision/`、`orchestration/recovery/`；`evaluation/detection/` |
| [EMERGE-Policy](emerge/README.md) | 角色分工、计划/恢复栈、前/中/后检查 | `orchestration/workflows/emerge.py`、`orchestration/planning/emerge.py`、`orchestration/assembly/emerge.py`；`evaluation/verification/emerge.py` |
| [EmbodiedEVO](embodied_evo/README.md) | Agent 内循环、代码工具、知识写入、冻结和新会话测试 | `orchestration/workflows/agent.py`、`orchestration/campaign/`；`execution/code/session.py`；`memory/knowledge/` |

`orchestration/registry.py` 负责工作流选择。保留 `embodied_evo` 注册名以兼容已有配置，它直接使用 `AgentWorkflow`，不需要一个空的专用子类。组件名称中的方法名用于说明算法来源；其他方案也可以使用这些公共实现。

## 配置能够修改什么

以默认 [example](example/README.md) 为例：

| 需求 | 修改 |
| --- | --- |
| 用最近交互或锚点历史组织上下文 | `memory.strategy` 与 `count` |
| 更换模型、环境或验证模型 | `services` 与 `bindings` |
| 开放直接动作、VLA、解析原语或 Skill | `actions`、`policies`、`primitives`、`skills` 与 `agent.policy.allowed_tools` |
| 动作后验证并限制失败恢复次数 | `method.name: verified_agent` 与 `verification` |
| 使用持久代码及知识读写 | `code_session` 与允许的工具，参照 EmbodiedEVO 配置 |
| 调整停止条件 | `max_decisions`、`max_tool_calls` 和各执行器预算 |

Agent 配置中的 `agent.policy.allowed_tools` 只允许使用工具，实际工具必须由对应能力配置注册。比如只写 `policy.run` 不会自动创建 VLA 服务；只写 `python.execute` 不会创建代码会话。

## 什么时候需要写代码

组合已有能力先改配置。确实需要当前组件没有的新算法时，在对应子系统实现它，再由方案选择：上下文选择放 Memory，检测与验证放 Evaluation，控制器和代码执行协议放 Execution，调用时序与角色协作放 Orchestration。

临时研究独有流程时，仍可以在自己的方法目录添加小的 `workflow.py`，配置为：

```json
{"method": {"name": "openrsi.methods.my_method.workflow:Workflow", "settings": {}}}
```

这是可选扩展，不是新建方法的必填项。工厂必须提供相应 `context_kind` 和 `run(context)`；这里只加载选中的可信 Python 代码。已有 entry point 插件也继续支持。工作流的取消、工具执行身份、记忆写入和实际动作计数仍由共享执行上下文负责，见 [工作流接口](../orchestration/workflows/README.md)。

## 当前边界与验证

不同方法使用不同运行协议：RoboICL 使用 launch 配置，RoboProbe 使用任务清单，Spotter 使用 reviewer 配置，Agent 方法使用服务/工具配置。`method.json` 保存真实 CLI 入口及配置参数；`methods show` 显示完整启动命令。不存在一个可以任意拼接所有协议的通用配置。

配置检查、CPU 行为测试和论文效果实验是不同层次。`tests/test_method_packages.py` 检查复制预设、配置装配、组件替换以及可选扩展；原方法测试继续验证其记忆、动作、验证和记录协议。真实效果需要匹配模型、任务、示范、预算和探索/测试条件的实验。

[代码规范](../../CONTRIBUTING.md) · [整体架构](../README.md) · [逐文件迁移](../../docs/method-components-migration-20261112.json)
