# 项目网站与展示数据

安装 RoboUse-RSI 后运行 `robouse-rsi website`，打开 `http://127.0.0.1:8092/`。主页包含架构介绍、交互榜单和轨迹回放。可用 `--port` 指定其他端口。从源码单独预览网站也可运行 `python3 -m http.server 8092 --bind 127.0.0.1 --directory website/static`。静态部署直接发布 [static 目录](static/) 的内容，并保留其相对路径。

| 内容 | 文件 | 更新方式 |
| --- | --- | --- |
| 公开评测结果 | [benchmark-results.json](static/benchmark-results.json) | 按已有结构填写方法、基准、子集和统计结果，同时更新数据日期 |
| 主页媒体 | [assets/](static/assets/) | 架构图、预览图和视频按用途命名，本地字体附带许可证 |
| 演示回合 | [ui/recordings/](static/ui/recordings/) | 一个回合一个目录，包含事件与评分 `episode.json`、三路相机帧 `frames/` 和同步视频 |

公开成绩的统计口径、已计分回合和复算命令见[评测文档](../docs/benchmark-results.md)。

回放选用三个完整回合，原生判定随回合展示。

| 方法与任务 | 基准 | 控制步 | 结果 | 可查看的记录 |
| --- | --- | ---: | --- | --- |
| RoboICL · Fold Clothes | RoboDojo | 60 | 失败 | 模型生成动作块、环境回执与三视角观测 |
| HexaShell · Pick Up Scissors | RoboDojo | 44 | 成功 | 四次代码生成与执行、工具输出和模型用量 |
| HarnessVLA · Prepare Coffee | RoboCasa365 Seen | 925 | 成功 | 读取任务经验、视觉定位和三次 OpenWAM 技能请求 |

剪刀与咖啡回合的图像按关键步抽样，视频覆盖完整回合。咖啡回放按仿真时间定位，模型用量与请求耗时未随源数据导出。两个回合的 `sourceRunId` 对应归档中的原始运行。

网站的 `/ui/` 和本地轨迹查看器的 `/demo/` 共用这份只读材料。自己的实验从 `robouse-rsi ui /path/to/runs` 打开。

新增演示时，在 [回放清单](static/ui/recordings/index.json) 注册回合。将媒体路径写成相对于回合 JSON 的路径，核对帧号、相机顺序和原始评分。提交前检查展示内容的授权范围，并移除凭据、私有服务地址与机器路径。模型权重、训练集和测试 fixtures 使用项目的外部资源目录。
