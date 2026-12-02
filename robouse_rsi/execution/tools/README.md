# tools：对 Agent 暴露的能力契约

工具模块回答“可以调用哪些能力、参数是否合法”。它不加载 benchmark，不拥有环境，也不运行 episode 或干预循环。

| 文件 | 职责 |
| --- | --- |
| `shell_registry.py`、`shell_protocol.py` | Shell 命令契约、参数解析和可选任务工具加载；接收注入的 EpisodeAPI，不启动仿真 |
| `robot_cells.py`、`robot_cell_schema.py` | Python cell 工具入口和参数契约；执行器位于 `execution/code` |
| `context.py`、`knowledge.py` | 工作上下文和知识操作，使用注入的存储与权限 |
| `access.py`、`delegation.py` | 角色工具可见范围、委托工具的参数声明与注册。子 Agent 的构建和调用见[委托装配](../../orchestration/assembly/delegation.py) |
| `capabilities.py` | 通用 Capability 注册与 JSON Schema 校验，保存注入的处理函数 |
| `registry.py` | 现有环境 RPC 的公开操作白名单与名称映射 |
| `api.py` | ModelAPI：校验参数后调用注入服务 |
| `validation.py` | 工具特有语义，如夹爪 open/close/hold 与 [-1, 1] 值域 |
| `probe.py`、`sensors.py` | 读取状态、图像及像素反投影接口 |
| `primitive.py` | 移动、旋转、夹爪及计划执行接口 |
| `policy.py` | 有界恢复窗口中的 policy 继续执行接口 |

通用注册表可以提供直接动作、感知、原语和 policy 委托。处理函数在装配阶段注入，由调用方的执行上下文调度。
`ModelAPI(service=...)` 是环境公开能力接口，连接由调用方注入；`call_cosmos` 是已有 wire 名称，可以接入不同 policy，并不代表只能调用 Cosmos。

客户端拒绝非有限数值、布尔/字符串坐标、非法夹爪值和负数/非整数像素。服务器仍负责实际动作限幅、剩余预算和权限检查。
不同动作协议的夹爪值域可以不同：这里的 RPC 工具使用 [-1, 1]；原生双臂动作使用 [0, 1]。它们不应共用一个无协议区分的转换函数。

直接连接远程原语服务：

```python
from robouse_rsi.execution.tools.remote import connect_tools
from robouse_rsi.execution.tools import PrimitiveTools

api = connect_tools("http://127.0.0.1:8420")
# api.state() 或 PrimitiveTools(api).nudge([0, 0, 0.01])
```

`PrimitiveTools`、`PolicyTools`、`ProbeTools` 和 `SensorTools` 都接收已构建的 API，不自行连接外部系统。

如何将能力加入 `allowed_tools`、设置策略委托预算，见 [工作流与 Agent 协作](../../orchestration/README.md)；连接与会话设置见 [服务指南](../../runtime/services/README.md)。

两种代码控制参考预设见 [HexaShell](../../methods/hexa_shell/README.md) 和 [PyRUA-Lean](../../methods/pyrua_lean/README.md)。公共流程在 `orchestration`，代码会话和超时在 `execution/code`，记录在 `runtime`；方法目录提供配置与特有机制。

默认 Shell 只加载通用命令。含先验的任务专用工具通过 `python -m robouse_rsi assets task-pack robodojo-shell` 按需准备，保存在核心包之外。下载后还需显式配置 `source_root` 才会加载。工具仍接收 RoboUse-RSI 的 EpisodeAPI，由同一运行流程调度。
