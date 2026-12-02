# 用 YAML 保存启动命令

`robouse-rsi launch` 把选定的 CLI 命令、参数、解释器和工作目录保存在一个文件中。要修改方法的算法、职责绑定或提示词，请使用[方法配置](../../methods/README.md)。

首次运行可使用 [RoboICL 快速开始配置](roboicl_quickstart.yaml)。它在 RoboDojo 上执行最多 10 个控制步，并将新回合保存到 `runs/quickstart`。环境准备与回放命令见[运行第一个回合](../../../docs/quickstart.md#运行第一个回合)。

从仓库根目录预览已有的启动文件，检查展开后的命令。去掉 `--dry-run` 后会启动实际进程。

```bash
robouse-rsi launch --config robouse_rsi/recipes/launch/icl_anchored.yaml --dry-run
robouse-rsi launch --config robouse_rsi/recipes/launch/icl_anchored.yaml --set action_horizon=20 --dry-run
```

[icl_anchored.yaml](icl_anchored.yaml) 选择 `icl align_blocks`，默认零示范、历史容量 25、动作窗口 10。参考方法 `methods run robo_icl` 有自己独立的默认值。

| 字段 | 含义 |
| --- | --- |
| `version`、`command` | 当前格式版本为 `1`。命令必须在 RoboUse-RSI 中注册，支持多级子命令 |
| `arguments` | 按顺序传入位置参数 |
| `options` | 键对应 CLI 选项，标量传一个值，列表传多个值。布尔值 `true` 添加开关，`false` 或 `null` 省略 |
| `python`、`cwd` | 可选的解释器与工作目录。这两个字段的相对路径以 YAML 文件为基准，传给目标命令的相对路径以工作目录为基准 |

`--set` 优先于文件内的同名选项，未指定项沿用目标命令的默认值。预览检查命令路由和参数展开，模型、环境与资产仍由目标入口在运行时检查。[CLI](../../cli/README.md) · [环境准备](../../../environment/README.md)
