# Methods：参考方法组合与专用机制

方法通过注册名选择工作流、组件、接口约束和实验协议。通用流程已移入 `orchestration/workflows`，方法专用的消息、动作和角色协议留在这里。

| 位置 | 职责 |
| --- | --- |
| `registry.py` | 内置方法、扩展 entry point 和执行上下文匹配 |
| `roboicl/` | 专家示范与 anchored ICL 的专用模型交互、动作执行、运行与回放 |
| `roboprobe/` | 直接控制策略、关节/末端决策及方法执行上下文 |
| `emerge/` | 多角色编排、任务证据状态、感知/验证委托与装配 |
| `embodied_evo/` | 代码与知识交互的参考工作流；会话和知识实现由公共子系统提供 |
| `hexashell/` | Shell 交互方式的专用宿主；cells 方式使用共享代码执行 |
| `pyrualean/` | 在共享原生代码控制器上的配置与行为预设 |

Spotter 和 RPent/HarnessVLA 复用通用监督、Agent、知识与探索能力，由配置与注册工作流组合；没有为每篇论文创建空目录。方法名不代表完整论文协议自动启用，具体支持范围由预设及验收证据确定。

通用流程在 [Orchestration](../orchestration/README.md)；详细调用接口及配置例子见 [工作流指南](../orchestration/workflows/README.md)。改变检测算法进入 Evaluation，改变筛查时机进入工作流，改变并发执行机制进入监督上下文。

外部插件仍使用 `openrsi.methods` entry point。Python 类位置已改变，但 `method.name`、CLI 命令和配置格式保持稳定；工作流必须声明匹配的 `context_kind`，不能通过更换名称获得执行器尚未实现的能力。
