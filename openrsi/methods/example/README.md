# 自定义方法示例

这个方法在普通 verified agent 上增加一项行为：规划器只读取最近 `history_limit` 条历史，而验证器继续读取完整的本轮反馈。它用于展示扩展方式，不代表一种已发表方法。

```bash
python -m openrsi methods create my_method
python -m openrsi agent --config openrsi/methods/my_method/settings.json --dry-run
```

复制后的目录包含：

```text
my_method/
├── __init__.py
├── workflow.py       # 本方法的执行逻辑
├── settings.json     # 模型、环境、工具、记忆、验证和预算
├── method.json       # 展示名称和已有 CLI 入口
└── README.md
```

`settings.json` 的 `method.name` 指向 `openrsi.methods.my_method.workflow:Workflow`。`method.settings` 作为构造参数传给类，不需要修改 `registry.py`。修改方法目录里的代码后，下次运行就会加载修改后的类。

## 如何修改

1. 修改 `method.settings.history_limit`，改变规划器看到的历史长度。
2. 修改 `workflow.py::prepare_decision`，改变本轮决策输入或提前返回 `Decision("finish", result=...)`。观察、反馈和工具清单来自 `DecisionInput`。
3. 改变整体顺序时实现 `run(context)`：调用 `context.decide(prepare=...)`、`context.execute(decision)`、`context.finish(status)`。预算、取消、调用去重、记忆写入和记录由共享 AgentRunner 负责。
4. 修改 `verification.max_recoveries`，改变失败后的恢复预算。`verification.verifier_role` 指向 `bindings` 中的模型角色；实际判断由 `evaluation.verification.SubgoalVerifier` 完成。
5. 修改 `memory.strategy` 为 `full`、`recent` 或 `anchored`，选择公共 Memory 算法。可执行工具由 `actions`、`policies`、`primitives`、`skills`、`code_session` 等配置启用，并列入 `agent.policy.allowed_tools`。

数据流是：`memory.ToolMemory → DecisionInput → Workflow → execution 的工具/策略 → ToolResult → evaluation 验证 → 下一轮决策`。`orchestration.assembly.agent.assemble` 完成装配，各模块的接口见 [架构说明](../../README.md)。如果现有上下文缺少要研究的操作，应扩展 `core` 契约和对应执行器，再让工作流调用。

## 运行与验证

```bash
# 不启动模型或仿真，检查配置和工作流类型
python -m openrsi agent --config openrsi/methods/example/settings.json --dry-run

# 配置中 LIBERO 环境和模型服务可用后，实际执行
python -m openrsi agent --config openrsi/methods/example/settings.json --output runs/custom-method

# CPU 测试验证历史选择、失败恢复、真实工具回执和新方法加载
python -m pytest tests/test_method_packages.py
```

默认设置是 LIBERO 的小预算示例。切换到其他环境时，同时修改服务、动作表示和工具约束；只改 benchmark 名称不保证兼容。VLA/WAM 通过 `policies` 绑定，模型权重和机器人动作布局仍需匹配。
