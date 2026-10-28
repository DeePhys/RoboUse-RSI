# Third-party components

当前通过 Git submodule 登记：

- [RoboDojo](https://github.com/robodojo-benchmark/RoboDojo)
- [RoboTwin](https://github.com/RoboTwin-Platform/RoboTwin)
- [OpenWAM](https://github.com/OpenWAM-Official/OpenWAM)
- [RPent](https://github.com/RLinf/RPent)

普通 clone 不会下载其内容。使用 `git submodule update --init <path>` 按需初始化。

历史实验项目不作为框架级依赖保存；需要的通用实现按职责归入 OpenRSI 对应模块。

官方 benchmark 应放在本目录并使用各自独立环境：

- `RoboDojo/`：`ROBODOJO_PYTHON`
- `RoboTwin/`：`ROBOTWIN_PYTHON`

OpenRSI 不复制其环境实现，只调用官方评测入口和环境生命周期。

按需初始化 RoboTwin：

```bash
git submodule update --init --depth 1 --filter=blob:none third_party/RoboTwin
```
