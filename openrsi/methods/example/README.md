# 用已有组件创建一个方法

这个示例通过配置组合四项已有能力：Agent 决策循环、最近交互记忆、直接机器人控制和动作后的独立验证。没有专用算法代码。

```bash
python -m openrsi methods create my_method
python -m openrsi agent --config openrsi/methods/my_method/settings.json --dry-run
```

```text
my_method/
├── __init__.py       # 包标记
├── settings.json     # 组件选择、模型、工具、记忆、验证和预算
├── method.json       # 展示名称、CLI 入口与配置参数
└── README.md
```

## 先改配置

`settings.json` 中的关键字段：

```json
{
  "method": {"name": "verified_agent"},
  "memory": {"strategy": "recent", "count": 8},
  "verification": {"verifier_role": "verifier", "max_recoveries": 1}
}
```

这只是完整配置的片段，直接编辑现有文件对应字段即可。

- 把 `memory.count` 改为 `3`：模型读取最近三个完整交互，原始记录仍全部保存。计数单位是交互，不是图片或消息条数。
- 把 `memory` 改为 `{"strategy": "full"}`：读取全部交互；改为 `{"strategy": "anchored", "count": 8}`：选择锚点并保留最新反馈。
- 把 `verification.max_recoveries` 改为 `0`：首次失败或未知验证后停止继续动作。
- 若不需要动作后验证，把 `method.name` 改为 `agent`，同时删除 `verification`。模型仍可根据工具反馈继续决策。
- 修改 `services.model` 和 `bindings.operator/verifier`：更换决策模型或独立验证模型。
- 在 `policies` 配置 VLA 并允许 `policy.run`，或添加 `code_session` 并允许 `python.execute`，即可使用已有执行能力。字段和权限分别参照 HarnessVLA、EmbodiedEVO 的完整设置。

配置中的 `planning` 注册计划工具；`actions` 注册直接动作工具；`agent.policy.allowed_tools` 决定模型可见的工具。模型不能仅靠声明一个工具名获得未装配的能力。

## 从更接近的方案开始

```bash
python -m openrsi methods create my_evo --from embodied_evo
python -m openrsi methods show my_evo
```

复制后保留源方案的运行协议与资源位置。八种方法各自的设置与组件归属见 [方法指南](../README.md)。并非所有方案都使用 `openrsi agent`；使用 `methods show` 查看实际入口。

## 需要新增算法时

仅当已有组件没有所需行为时再写代码。新增通用能力放入相应子系统；方法自己的少量编排可以用可选 Python 工厂接入，见 [工作流扩展](../../orchestration/workflows/README.md)。创建配置方案不需要继承 `Workflow` 或复制执行循环。

默认设置使用 LIBERO 与模型服务。`--dry-run` 检查配置和装配，不启动模型推理或物理仿真。真实运行前准备对应服务。CPU 验证见 `tests/test_method_packages.py`；它不代表论文成功率。
