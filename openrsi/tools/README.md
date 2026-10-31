# tools：对 Agent 暴露的能力契约

工具模块回答“可以调用哪些能力、参数是否合法”。它不加载 benchmark，不拥有环境，也不运行 episode 或干预循环。

| 文件 | 职责 |
| --- | --- |
| `capabilities.py` | 通用 Capability 注册与 JSON Schema 校验，保存注入的处理函数 |
| `registry.py` | 现有环境 RPC 的公开操作白名单与名称映射 |
| `api.py` | ModelAPI：校验参数后调用注入服务或 RPC |
| `validation.py` | 工具特有语义，如夹爪 open/close/hold 与 [-1, 1] 值域 |
| `probe.py`、`sensors.py` | 读取状态、图像及像素反投影接口 |
| `primitive.py` | 移动、旋转、夹爪及计划执行接口 |
| `policy.py` | 有界恢复窗口中的 policy 继续执行接口 |

通用注册表可以提供直接动作、感知、原语和 policy 委托。处理函数由 runtime 注入，执行由 runtime 调度。
`ModelAPI` 是现有环境服务的固定 RPC 接口；`call_cosmos` 是已有 wire 名称，可以接入不同 policy，并不代表只能调用 Cosmos。

客户端拒绝非有限数值、布尔/字符串坐标、非法夹爪值和负数/非整数像素。服务器仍负责实际动作限幅、剩余预算和权限检查。
不同动作协议的夹爪值域可以不同：这里的 RPC 工具使用 [-1, 1]；原生双臂动作使用 [0, 1]。它们不应共用一个无协议区分的转换函数。
