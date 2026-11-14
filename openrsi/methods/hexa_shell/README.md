# HexaShell

方法 ID：`hexa_shell`。配置入口：[settings.yaml](settings.yaml)；部署配置：[runtime.yaml](runtime.yaml)。

默认采用 persistent robot cells 与共享机器人 APIs。模型决定下一段代码，执行层保留会话状态；可通过 `skill_file` 注入文本指导。旧 shell 模式另有执行器，不与 cells 协议混用。

## 本方法的设置

实验参数集中在 [settings.yaml](settings.yaml)，服务连接和资源路径位于 [runtime.yaml](runtime.yaml)。`method.yaml` 只保存名称和简介。设置位于 `components.<名称>`，`roles` 绑定五类功能职责；公共接口通过 `defaults` 加载。完整结构见 [配置指南](../README.md)。

本方法的组件：`loop`、`coder`、`images`、`code_policy`。共享职责不会额外发起调用。

| 字段 | 作用 |
| --- | --- |
| `method` | 外层 native_policy 流程 |
| `cell_method` | 内层 robot_cells 流程；可指定自定义 Python 工厂 |
| `images_max` / `images_low` | 图像上下文窗口 |
| `cell_cpu_seconds` / `cell_idle_seconds` / `cell_total_seconds` | 代码执行限额 |
| `skill_file` | 可选、显式绝对路径的技能文档 |
| `motion` | 选择已实现的运动版本 |

## 实现与扩展

cells 执行器在 `execution/code/cells`，通用流程在 `orchestration/workflows/robot_cells.py`。`execution/code/shell/controller.py` 提供旧 shell 协议。机器人 API 和动作 preflight 复用 Execution/Robotics；任务包校验由 `integrations/hexashell` 负责。

## 使用

```bash
python -m openrsi methods run hexa_shell --dry-run
python -m openrsi methods run hexa_shell
```

本预设不自动生成并发布新技能文档。测试应区分运行证据、技能草稿和经审核使用的技能文本；存在 skill_file 不代表可执行 Skill 进化。

创建自己的方法见 [示例](../example/README.md)；整体扩展边界见 [方法指南](../README.md)。

## 提示词和记忆

具体入口、可配置字段和输出格式见 [八种方法的代码核对](../../../docs/method-context-design.md)。这些入口按实际运行协议区分；不支持的组合不会自动降级。

## 按职责修改

`settings.yaml` 的 `components.code_policy.execution.robot_api` 选择本轮启用的机器人接口；签名和说明从实际 Python API 生成，未启用的调用在 host 派发前拒绝。`settings.yaml → components.coder.execution.system_prompt_files` 选择指导文档，`prompts/api.md` 的 `{{robot_api}}` 由真实契约替换。同一文件的 `components.images.execution.images_max/images_low` 管理图像窗口，`components.code_policy.execution.max_turns/max_wall_seconds` 管理调用与时间预算。新增接口还需实现代理和 host 的公共工具契约，不能只往列表中写一个名字。
