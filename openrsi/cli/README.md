# CLI：终端适配层

CLI 只解析参数、选择入口、调用实现模块、输出结果和退出码。命令入口按用途分组，业务实现位于对应子系统。

```text
cli/
├── main.py                  # 统一命令路由：命令 → 文件中的函数
├── dispatch.py              # 旧命令和 PipelineConfig 入口适配
├── output.py                # 终端 JSON 输出
├── run_commands.py          # agent、explore、ICL、批次、监督运行、benchmark 启动
├── serve_commands.py        # 模型/环境服务启动、健康与配额检查
├── evaluate_commands.py     # 评估、跟踪、定向/分支评估、smoke test
├── methods_commands.py      # 方法列表、复制、配置预览与运行
├── memory_commands.py       # 记忆构建、标注、检索、示范、记账入口
├── assets_commands.py       # 模型下载、benchmark 数据准备入口
├── analysis_commands.py     # 报告、回放、对照统计、实时界面与记录整理入口
├── tools_commands.py        # 模型工具及操作者工具入口
├── supervision_commands.py  # 筛查、筛查服务检查、判定 API 入口
└── scripts/                 # 配置启动与兼容 shell 入口
```

例如 `memory_commands.select()` 解析终端参数，然后调用 `openrsi/memory/` 完成检索。后者是功能实现，前者是访问方式。Python 程序可直接调用功能实现，无需依赖 CLI。

`tools_commands.model()` 经 `integrations.transport.tools.connect_tools()` 绑定远程服务，再调用 `execution.tools.ModelAPI`；`tools_commands.harness()` 是操作者入口，可以使用不向模型公开的评分和实验操作。两者合并在一个命令文件中并不合并权限，权限与参数验证仍由 `execution/tools/registry.py`、`execution/tools/api.py` 维护。

## 使用统一入口

外部使用和仓库内启动器统一采用 `openrsi` 或 `python -m openrsi`（内部启动器也使用 `python -m openrsi.cli.main`）。在项目根目录执行，例如：

```bash
openrsi methods list
openrsi methods run robo_icl --dry-run
openrsi memory select --help
openrsi serve robocasa --help
openrsi benchmark robotwin --smoke-test --output runs/smoke/robotwin
openrsi icl-batch --help
openrsi analysis paired RUN_NAME
openrsi ui runs --port 8765
openrsi organize-artifacts runs/<run_id>
```

`main.py` 将命令映射到 `文件:函数`，例如 `memory select` → `memory_commands:select`。命令函数按需导入业务实现；仅查看帮助不应启动模型或仿真。

脚本和外部调用应使用上述统一入口，不应依赖内部命令函数的文件位置。`serve robodojo` 供 RoboDojo 工作进程使用，`quota` 供脚本检查模型响应中的配额错误。

旧 `run`、`policy`、`judge` 保留配置/部署语义；`summary` 使用与 `analysis paired` 相同的统计模块。部署流程由 `runtime/launch/` 承载。

## 功能归属

| 功能 | 实现位置 |
| --- | --- |
| 进程启动、清理、ICL 批次 | `runtime/launch/` |
| 监督证据保存与评分真值隔离 | `runtime/evidence.py` |
| 遥测上下文格式 | `memory/context/` |
| 测量偏差判断 | `evaluation/detection/telemetry.py` |
| HTTP 健康检查 | `integrations/transport/health.py` |
| 实时实验界面 | `ui/server.py`；读取来自 `evaluation/records/live.py` |
| 已结束实验的附件分类与格式化 | `runtime/recording_migration.py`，保留原目录备份 |
| 已保存结果的对照统计 | `evaluation/comparison/paired.py` |
| 图像编码与拼图 | `utils/image/` |

端口占用只等待或报错，不授权终止占用者；启动器只清理自己创建的进程。显式 `SIM_MANAGED=1` 仍通过 RPC 请求外部管理的服务重启。远端断连后的服务回收受远端 shell/容器生命周期影响。

ICL 批次保留日志、退出码、profile、来源哈希和 latest-batch 指针，第一条失败即停止。许可接受状态、密钥和代理设置由调用环境提供。

## 配置与运行

可变默认设置在 `config/defaults/cli.json`，具体运行使用 `config/launch/*.yaml`。CLI 保留参数语法和校验，不内嵌实验配置。

```bash
openrsi launch --config openrsi/config/launch/icl_anchored.yaml --dry-run
bash openrsi/cli/scripts/launch.sh openrsi/config/launch/icl_anchored.yaml --dry-run
```

配置格式、覆盖优先级和示例见 [配置驱动运行](../config/launch/README.md)。

`agent --config ...` 和 `explore --config ...` 分别交给对应运行器装配，方法由配置中的 `method` 选择。CLI 不实现决策循环、风险升级或经验发布顺序；自定义流程通过 `openrsi.methods` 扩展入口安装后按名称选用。`explore` 的内部 Agent 流程配置在 `run.method`；各入口不能任意互换方法，详见 [Methods](../methods/README.md)。

Agent、探索和 policy 评测未指定 `--output` 时，自动创建实验名 / 时间与种子目录；ICL 和 RoboDojo 使用 `--results-root` 作为父目录。可用 `--experiment-name` 指定实验组，详见[实验命名](../runtime/NAMING.md)。

已结束实验的顺序命名整理：`python -m openrsi organize-records <run>`，实现位于 `runtime/recording/names_migration.py`，同步更新日志、附件及训练引用。

训练数据提取：`python -m openrsi datasets finalize runs/<experiment>/<run>`。默认汇入 `data/datasets/default/`；首次导出可用 `--output <collection>` 指定其他集合。运行结束时自动执行同样的提取，日志保留在 `runs/`。见 [训练数据](../runtime/DATASETS.md)。

`openrsi campaign --config <yaml> [--dry-run]` 启动跨场景探索、知识冻结与独立测试；CLI 解析参数，`orchestration/campaign` 组织阶段，方法配置提供装配。见[配置示例](../config/embodied_evo.campaign.yaml)和[研究流程](../../docs/research-workflows.md)。
