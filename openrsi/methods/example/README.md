# 从配置和 Python 装配开始创建方法

本例组合最近交互、直接机器人动作和动作后验证。[assembly.py](assembly.py) 展示如何通过公共库装配这些组件；执行循环、预算和记录仍由公共运行器负责。

```bash
python -m openrsi methods create my_method
python -m openrsi methods run my_method --dry-run
```

在 `settings.yaml` 中选择组件、任务和运行预算，在 `runtime.yaml` 中设置模型服务、环境连接及部署默认值：

- `components.history.memory.count = 3`：只向决策模型返回最近三个完整交互，原始记录全部保留。
- 将 `components.history.memory` 改为 `{name: full, count: null}`：使用完整历史。
- `components.verifier.verification.verification.max_recoveries = 0`：验证失败或未知后停止动作。
- 不需要独立验证时，删除 `components.verifier` 和 `roles.evaluation`，并将 `components.loop.workflow.name` 改为 `sequential`。
- 在 `components.executor.execution` 中配置 `policies` 或 `code_session`，并在 `settings.yaml` 的 `components.controller.agent.allowed_tools` 中允许对应工具。

以上命令从项目根目录执行；创建操作会写入 `openrsi/methods/my_method/`，请使用未占用的名称。默认配置需要 LIBERO 和模型服务；dry-run 不启动它们。工具权限与工具注册是两回事，只写允许调用的名字不会创建能力。

## 阅读和修改装配

`settings.yaml → assembly.factory` 指向 `assembly.py:build`。复制方法时，该路径和方法内部导入会自动指向新目录。删除 `assembly` 字段即可采用公共默认装配，其他组件设置仍然生效。

`build()` 接收已经建立的服务访问对象与选中的工作流，依次创建机器人能力、工具集合、记忆和 Agent，最后返回 `AgentComponents`。它不启动第二套执行循环，也不关闭调用者拥有的服务。

| 修改目标 | 入口 |
| --- | --- |
| 提示词、输出格式、工具权限 | `settings.yaml → components.controller.agent`；底层默认值在 `runtime.yaml → agent.policy` |
| 历史选择 | `settings.yaml → components.history.memory` |
| 角色专属上下文 | 配置 `context.factory` 或在 `assembly.py` 替换 `build_context`；实现 `build(...) → DecisionInput` |
| 新能力 | 使用所属子系统的实现，将工具适配器注册到 `tools` |
| 工作流与验证 | 配置选择，装配阶段调用 `bind_workflow` 注入组件 |

上下文构造器只改变模型收到的信息；Runner 继续把每次实际执行结果写入同一个 memory。不要为了隐藏历史删除底层记录。

## 不依赖代码会话的知识工具

在 `components.history.memory` 中增加 `knowledge`：

```yaml
knowledge:
  root: data/my_method/knowledge
  frozen_root: data/my_method/frozen
  access: write
  publication: agent
```

在 Agent 的 `allowed_tools` 中加入需要的 `knowledge.read`、`knowledge.write`、`knowledge.freeze`。只读测试使用 `access: "read"`，只允许 `knowledge.read`，并准备已有的冻结快照。

知识工具可以单独使用，也可以与 `code_session` 组合。组合时，代码配置保留 `phase` 和执行预算，知识路径与发布权限只在 `knowledge` 声明；`playground` 对应可写知识，`test` 对应只读知识。知识路径不要同时在 `knowledge` 和 `code_session` 两处声明。

需要自定义记忆选择时，在自己的目录增加 `memory.py`，实现 `configure` 和 `build`，由 `components.history.memory.factory` 指向该类。也可从 RoboICL 开始，复用并修改 anchor 算法：

```bash
python -m openrsi methods create my_icl --from robo_icl
python -m openrsi methods run my_icl --dry-run
```

配置格式、继承规则、接口和 HarnessVLA 阶段开关见 [方法指南](../README.md)。公共执行器、预算、记录和环境生命周期不需要复制。

## 提示词修改入口

主 Agent 的文字在 `prompts/controller.md`，由 `settings.yaml → components.controller.agent.instructions_file` 选择。修改文字无需修改 `assembly.py`；该文件仅用于展示公共组件的装配。
