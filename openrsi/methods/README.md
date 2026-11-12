# 方法开发

`methods/` 是研究者定义和修改方案的入口。每个方法有自己的设置与说明，专用算法保留在方法目录；公共记忆、执行、验证和编排由对应子系统提供。

| 方法目录 | 设置控制什么 | 主要实现 |
| --- | --- | --- |
| [roboicl](roboicl/README.md) | 专家轨迹、历史选择、动作块、任务条件 | `policy/`、`rollout.py`、Memory |
| [roboprobe](roboprobe/README.md) | 任务布局、joint/eef 控制与预算 | `agents/`、`execution.py`、Robotics |
| [pyrualean](pyrualean/README.md) | 代码模型、持久会话、时间预算、可选 VLA | `runner.py`、Execution code |
| [hexashell](hexashell/README.md) | cells 工作流、图像窗口、机器人 API、技能文档 | Execution cells、`runner.py` |
| [harness_vla](harness_vla/README.md) | 冻结 VLA、解析原语、经验目录 | AgentWorkflow、Memory、Execution |
| [spotter](spotter/README.md) | 筛查、专家确认、接管和修复验证 | WindowSupervisionWorkflow、Evaluation、Recovery |
| [emerge](emerge/README.md) | 角色分工、任务分支、监控和恢复 | `workflow.py`、`assembly.py`、`state.py` |
| [embodied_evo](embodied_evo/README.md) | 探索/测试、代码预算、知识写入与冻结 | `workflow.py`、Execution session、Memory knowledge |
| [example](example/README.md) | 可运行的自定义方法起点 | 本地 Workflow + 公共 verifier/executor |

```bash
python -m openrsi methods list
python -m openrsi methods show spotter
python -m openrsi methods create my_method
python -m openrsi agent --config openrsi/methods/my_method/settings.json --dry-run
```

## 一个方法目录包含什么

`settings.json` 交给现有运行入口，字段遵循该执行器的配置契约。`method.json` 保存名称、说明、命令和配置参数，用于发现方法。`README.md` 说明模块组合、可修改字段、运行条件和验收内容。需要专用算法时才添加 `workflow.py`、Agent 或角色实现；复用公共流程不需要空子类。

各方法的设置类型不同：RoboICL 使用启动配置，RoboProbe 使用任务清单，Spotter 使用 reviewer 配置，Agent 方法使用服务/工具装配配置。`methods show` 显示相应的真实入口，不把不同运行协议伪装成同一种流程。

## 新方法如何调用公共能力

配置中指定工作流：

```json
{
  "method": {
    "name": "openrsi.methods.my_method.workflow:Workflow",
    "settings": {"history_limit": 8}
  }
}
```

这是一段完整运行配置中的字段。加载器导入指定 Python 工厂，把 `settings` 作为关键字参数传入，再检查 `context_kind` 和 `run(context)`。仅加载选中的方法；不用扫描导入所有用户代码，也不用改全局注册表。该字段用于可信的本地 Python 扩展，配置不是执行沙箱。

共享 Agent 装配器根据设置绑定模型、Memory、工具/策略、代码会话和验证器，然后执行工作流。示例在完整验证之后裁剪规划器的历史视图；修改 `history_limit` 会改变规划输入，而保存的原始记忆保持完整。

| 想改什么 | 在哪里改 |
| --- | --- |
| 模型、工具、记忆策略、执行预算 | 方法自己的 `settings.json` |
| 本轮输入、调用顺序、重试和退出条件 | 方法的 `workflow.py` |
| 记忆检索、上下文选择和知识提炼算法 | `memory/`，再由方法选择或装配 |
| 检测、任务验证和评分算法 | `evaluation/` |
| 新工具、代码协议、VLA/Skill 执行 | `execution/` |
| 新机器人感知、几何和运动能力 | `robotics/` |
| 模型供应商、仿真器与传输协议 | `integrations/` |

工作流使用 `core` 的执行上下文：`agent`、`window_supervision`、`native_policy`、`robot_cells` 等不是任意可互换的接口。增加上下文尚未支持的操作时，需要先扩展契约和对应执行器。预算、取消、实际动作计数、调用去重和记录由执行器负责。

已有注册名和外部 `openrsi.methods` entry point 继续支持；共享流程见 [工作流说明](../orchestration/workflows/README.md)。不要用包扫描或导入副作用注册方法。

## 验证自己的修改

先运行 dry-run 检查配置和装配，再使用 CPU 环境测试方法顺序、反馈、预算与恢复，最后运行匹配任务和预算的模型实验。`tests/test_method_packages.py` 验证本地工厂加载、创建方法、设置生效，以及公共 Memory/Execution/Verification 的协作。通过这些测试不等于复现论文成功率。

代码规范见 [CONTRIBUTING.md](../../CONTRIBUTING.md)。现有 `config/` 实验预设保持各自条件，不随方法起点设置自动改写。
