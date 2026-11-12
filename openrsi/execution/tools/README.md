# tools：对 Agent 暴露的能力契约

工具模块回答“可以调用哪些能力、参数是否合法”。它不加载 benchmark，不拥有环境，也不运行 episode 或干预循环。

| 文件 | 职责 |
| --- | --- |
| `shell_registry.py`、`shell_protocol.py` | Shell 命令契约、参数解析和可选任务工具加载；接收注入的 EpisodeAPI，不启动仿真 |
| `python_cells/` | Python 工具契约、机器人原语和 backend 接口；cell/program 执行器位于 `execution/code/dialogue` |
| `capabilities.py` | 通用 Capability 注册与 JSON Schema 校验，保存注入的处理函数 |
| `registry.py` | 现有环境 RPC 的公开操作白名单与名称映射 |
| `api.py` | ModelAPI：校验参数后调用注入服务 |
| `validation.py` | 工具特有语义，如夹爪 open/close/hold 与 [-1, 1] 值域 |
| `probe.py`、`sensors.py` | 读取状态、图像及像素反投影接口 |
| `primitive.py` | 移动、旋转、夹爪及计划执行接口 |
| `policy.py` | 有界恢复窗口中的 policy 继续执行接口 |

通用注册表可以提供直接动作、感知、原语和 policy 委托。处理函数由 runtime 注入，执行由 runtime 调度。
`ModelAPI(service=...)` 是环境公开能力接口，连接由调用方注入；`call_cosmos` 是已有 wire 名称，可以接入不同 policy，并不代表只能调用 Cosmos。

客户端拒绝非有限数值、布尔/字符串坐标、非法夹爪值和负数/非整数像素。服务器仍负责实际动作限幅、剩余预算和权限检查。
不同动作协议的夹爪值域可以不同：这里的 RPC 工具使用 [-1, 1]；原生双臂动作使用 [0, 1]。它们不应共用一个无协议区分的转换函数。

直接连接远程原语服务：

```python
from openrsi.integrations.transport.tools import connect_tools
from openrsi.execution.tools import PrimitiveTools

api = connect_tools("http://127.0.0.1:8420")
# api.state() 或 PrimitiveTools(api).nudge([0, 0, 0.01])
```

`PrimitiveTools`、`PolicyTools`、`ProbeTools` 和 `SensorTools` 都接收已构建的 API，不自行连接外部系统。

如何将能力加入 `allowed_tools`、设置策略委托预算，见 [Agent 指南](../../orchestration/agents/README.md)；连接与会话设置见 [服务指南](../../runtime/services/README.md)。

两种代码控制参考预设见 [Shell 工具流程](../../../docs/hexashell.md) 和 [Python cells 流程](../../../docs/pyrualean.md)。流程算法放在 `methods`，进程/超时与记录放在 `runtime`，模型和 benchmark 连接放在 `integrations`。

默认 Shell 只加载通用命令。含先验的任务专用工具通过 `python -m openrsi assets task-pack robodojo-shell` 按需准备，保存在核心包之外。下载后还需显式配置 `source_root` 才会加载。工具仍接收 OpenRSI 的 EpisodeAPI，由同一运行流程调度。
