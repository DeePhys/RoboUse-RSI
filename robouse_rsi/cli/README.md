# 命令行入口

安装后使用 `robouse-rsi`。同一 Python 环境也可通过 `python -m robouse_rsi` 调用。先执行 `robouse-rsi --help`，或在具体子命令后加 `--help` 查看参数。

| 任务 | 命令 |
| --- | --- |
| 发现方法、检查最终配置 | `robouse-rsi methods list`、`robouse-rsi methods run robo_icl --dry-run` |
| 复制方法以修改提示词或组件 | `robouse-rsi methods create my_method --from robo_icl` |
| 使用明确的实验配置 | `robouse-rsi methods run --config /path/to/settings.yaml` |
| 保存和重放一组 CLI 参数 | `robouse-rsi launch --config /path/to/launch.yaml --dry-run` |
| 连接仿真器或模型服务 | `robouse-rsi serve robodojo --help`、`robouse-rsi serve policy --help` |
| 回放实验或整理训练样本 | `robouse-rsi ui /path/to/run`、`robouse-rsi datasets finalize /path/to/run` |

`methods run --dry-run` 解析方法和组件，`launch --dry-run` 展开将要执行的命令。执行真实任务前，请按基准准备解释器、资产和服务，结束后从运行目录查看原生评分与执行记录。[方法配置](../methods/README.md) · [启动配置](../recipes/launch/README.md) · [轨迹查看器](../ui/README.md) · [数据导出](../runtime/DATASETS.md)

## 代码入口

[main.py](main.py) 将命令名映射到 [commands/](commands/) 下的处理函数。添加子命令时，在对应主题的模块里定义参数和处理函数，再登记路由。运行方法的入口在 [commands/run.py](commands/run.py)，管理方法定义的入口在 [commands/methods.py](commands/methods.py)。

[dispatch.py](dispatch.py) 处理早期命令语法。顶层的 `tool_worker`、`roboscope_bridge` 和 `roboscope_policy` 是可通过 `python -m` 单独启动的进程入口；[scripts/](scripts/) 提供 Shell 启动脚本。
