# 项目网站与展示数据

安装 RoboUse-RSI 后运行 `robouse-rsi website`，打开 `http://127.0.0.1:8092/`。主页包含架构介绍、交互榜单和轨迹回放。可用 `--port` 指定其他端口。静态部署直接发布 [static 目录](../robouse_rsi/website/static/) 的内容，并保留其相对路径。

| 内容 | 文件 | 更新方式 |
| --- | --- | --- |
| 公开评测结果 | [benchmark-results.json](../robouse_rsi/website/static/benchmark-results.json) | 按已有结构填写方法、基准、子集和统计结果，同时更新数据日期 |
| 主页媒体 | [assets/](../robouse_rsi/website/static/assets/) | 架构图、预览图和视频按用途命名，本地字体附带许可证 |
| 演示回合 | [ui/recordings/fold_clothes/](../robouse_rsi/website/static/ui/recordings/fold_clothes/) | 一个回合一个目录，包含事件与评分 `episode.json`、三路相机帧 `frames/` 和同步视频 |

折衣服记录来自 RoboICL 在 RoboDojo 的一次运行，含 60 个控制步、36 个阶段事件和 180 张相机图，环境评分为 0。网站的 `/ui/` 和本地轨迹查看器的 `/demo/` 共用这份只读材料。自己的实验从 `robouse-rsi ui /path/to/runs` 打开。

新增演示时，将媒体路径写成相对于回合 JSON 的路径，核对帧号、相机顺序和原始评分。提交前检查展示内容的授权范围，并移除凭据、私有服务地址与机器路径。模型权重、训练集和测试 fixtures 使用项目的外部资源目录。
