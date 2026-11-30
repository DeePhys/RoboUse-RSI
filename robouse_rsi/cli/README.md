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
| 查看固定版本复现入口 | `robouse-rsi reproduce --help` |

`methods run --dry-run` 解析方法和组件，`launch --dry-run` 展开将要执行的命令。执行真实任务前，请按基准准备解释器、资产和服务，结束后从运行目录查看原生评分与执行记录。[方法配置](../methods/README.md) · [启动配置](../recipes/launch/README.md) · [轨迹查看器](../ui/README.md) · [数据导出](../runtime/DATASETS.md)
