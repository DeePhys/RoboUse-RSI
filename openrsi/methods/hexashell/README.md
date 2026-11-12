# HexaShell

默认采用 persistent robot cells 与共享机器人 APIs。模型决定下一段代码，执行层保留会话状态；可通过 `skill_file` 注入文本指导。旧 shell 模式另有执行器，不与 cells 协议混用。

## 本方法的设置

直接编辑 [settings.json](settings.json)。`method.json` 仅描述已有入口，用于 `openrsi methods list/show`，不启动服务。这里的设置是可编辑的方法起点；`config/` 中已有实验预设继续保留各自的实验条件。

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
python -m openrsi hexashell --mode cells --config openrsi/methods/hexashell/settings.json --task general_pickup --dry-run
```

本预设不自动生成并发布新技能文档。测试应区分运行证据、技能草稿和经审核使用的技能文本；存在 skill_file 不代表可执行 Skill 进化。

创建自己的方法见 [示例](../example/README.md)；整体扩展边界见 [方法指南](../README.md)。
