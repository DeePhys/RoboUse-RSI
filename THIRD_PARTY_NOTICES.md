# 第三方来源与许可

RoboUse-RSI 自有代码采用 [Apache-2.0](LICENSE)。下表中的第三方组件保留原有版权和许可；项目许可证不替代这些声明，也不为未获授权的上游代码提供授权。

相同的 Apache-2.0 条款统一引用根目录 `LICENSE`；不同作者的 MIT 许可证保留在 `licenses/`。上游通知收录于 [NOTICE](NOTICE)，当前适配与修改范围见[来源记录](docs/provenance/README.md)，源码中的版权与适配声明继续保留。

| 来源 | RoboUse-RSI 中的适用范围 | 许可 |
| --- | --- | --- |
| <a id="roboprobe"></a>[RoboProbe](https://github.com/RoboProbe/RoboProbe) | 末端目标、运动规划、轨迹上下文及相关工具 | [Apache-2.0](LICENSE) |
| <a id="roboicl"></a>[RoboICL](https://github.com/Mosi-AI/RoboICL) | 专家轨迹、历史选择、动作对话及相机相关适配 | [MIT，含原作者版权](licenses/RoboICL-MIT.txt) |
| <a id="pyrua-lean"></a>[PyRUA-Lean](https://github.com/DAGroup-PKU/PyRUA-Lean) | 在线代码会话、RoboDojo 感知／控制；保留其 RPent 来源 | [Apache-2.0](LICENSE) |
| <a id="hexashell"></a>[HexaShell](https://github.com/HexaFuture/HexaShell) | 代码会话、机器人 API、感知与运动；旧 shell 和通用 cells 分别记录来源 | [Apache-2.0](LICENSE) |
| <a id="rpent"></a>[RPent / HarnessVLA](https://github.com/RLinf/RPent) | 经验管理、感知与控制原语、策略停止规则和冻结计划 | [Apache-2.0](LICENSE) |
| <a id="spotter"></a>[Spotter](https://github.com/zqc3117/Spotter) | 监督、筛查、模型传输与恢复；其中 RPent 派生部分保持 Apache-2.0 | [MIT](licenses/Spotter-MIT.txt) / [Apache-2.0](LICENSE) |
| <a id="emerge-policy"></a>[EMERGE-Policy](https://github.com/EMERGE-Policy/EMERGE-Policy) | 知识文档、计划协调、验证及通用提示 | 固定版本 `docs/LICENSE` 为 [Apache-2.0](LICENSE)，但 `pyproject.toml` 声明 MIT；差异保留，未替上游重新授权 |
| <a id="robodojo"></a>[RoboDojo](https://github.com/RoboDojo-Benchmark/RoboDojo) | 迁入的观测与执行适配片段；仿真器和任务资产另行安装 | [MIT，含原作者版权](licenses/RoboDojo-MIT.txt) |
| <a id="flashvla"></a>[FlashVLA](https://github.com/z-lab/flashvla) | 外部 Pi0.5 模型与 processor 调用；依赖按需安装 | [Apache-2.0](LICENSE) |
| <a id="xpolicylab"></a>[XPolicyLab](https://github.com/XPolicyLab/XPolicyLab) | 图像预处理、模型状态与输入转换等适配片段 | [Apache-2.0](LICENSE) |

固定 commit、文件映射和修改范围见[来源记录](docs/provenance/README.md)与各方法指南。公共算法按功能分布在多个目录，许可归属以具体源码和来源记录为准。

**EmbodiedEVO：** 当前参考版本未明确项目级许可。RoboUse-RSI 保留独立实现边界，未迁入其上游源码、Prompt、任务 recipe 或已学习知识；具体保留项和排除项见[集成记录](docs/provenance/integration-sources.json)。

**外部依赖与资产：** 单独安装的模型、benchmark、权重、数据和经验包遵循各自条款。此清单不表示把所有运行依赖重新授权为 Apache-2.0；论文引用和项目致谢也不替代代码许可声明。

## 外部集成的许可范围

下表列出单独安装的代码和资产。具体版本、接口和许可文件见[许可清单](docs/provenance/license-inventory.json)。这些组件不随 RoboUse-RSI wheel 分发，请保留各组件附带的许可证。

| 外部集成 | 固定版本的许可及适用范围 |
| --- | --- |
| RoboCasa、RoboTwin、LIBERO、LIBERO-PRO、robosuite | 代码为 MIT；任务资产与数据另查 |
| OpenWAM、RLinf、FlashVLA、OpenPI | 代码为 Apache-2.0；OpenPI 还附带 Gemma 条款，权重单独核验 |
| SAM3 | SAM License，涵盖代码及权重；不是 Apache-2.0 |
| cuRobo | RoboTwin 的固定旧版为 NVIDIA License；另用新版为 Apache-2.0，并有独立资产许可 |
| Isaac Lab／Isaac Sim | Isaac Lab 主体 BSD-3-Clause、mimic 部分 Apache-2.0；Isaac Sim 使用 NVIDIA 专用条款 |
| LeRobot、LLaMA-Factory、Transformers／MuJoCo、SAPIEN | 已查版本分别为 Apache-2.0／MIT（SAPIEN）；传递依赖和二进制组件保留各自声明 |
| Qwen、Pi0.5 权重、RPent memory、tokenizer、任务包 | 逐份按模型卡、数据集声明、基础模型条款和包内通知核验；未明确项列入核验表 |
| RoboScope-Kit、用户自带模型、远程服务 | 尚未核验或依具体版本／服务约定，不推定由 RoboUse-RSI 的许可覆盖 |

## 待确认事项

使用或分发下列组件前，请留意对应版本的条款和来源信息。

| 组件或资产 | 版本信息 | 使用时需注意 |
| --- | --- | --- |
| EMERGE | 固定版本的 `docs/LICENSE` 为 Apache-2.0，`pyproject.toml` 声明 MIT | 两处声明存在冲突，适用的许可条款尚待上游澄清。 |
| XPolicyLab | 已有来源声明，但原始适配 commit 未记录 | Apache 文本已核对；核验用版本与适配来源版本明确区分 |
| Spotter 部分候选选择／分支采集文件 | 源码提到的 `rpc/run_remote_robocasa_*` 路径未能与固定版本完全对应 | 保留原来源说明，精确文件映射仍待补证；已确认的 RPent 派生文件补齐声明 |
| SAM3 来源定位 | 环境清单写官方仓库，本地来源回执指向 RLinf fork | SAM License 原文已核对；仓库与 commit 对应关系待确认 |
| RPent memory | 固定数据集卡无许可字段，根目录 LICENSE 返回 404 | 不以 RPent 的代码许可替代数据许可 |
| LIBERO Pi0.5 checkpoint | 固定版本 README／LICENSE 返回 404 | 权重许可待明确；404 不等于确定没有许可 |
| PaliGemma tokenizer | OpenPI 附带 Gemma 条款，单独 GCS 文件无许可回执 | 标注 Gemma 相关条款及资产范围待确认 |
| RoboScope-Kit | 现有许可清单未收录该固定版本的许可文本 | 使用该版本时需向上游确认许可。 |
| 用户自行提供的 checkpoint／API | 不存在适用于所有模型和服务的统一许可 | 使用时核对具体权重、基础模型及服务条款 |

本清单涵盖已登记的集成与下载资源。更换版本或分发外部运行环境时，还需检查传递依赖和二进制组件的声明。以 ShareGPT 或 LeRobot 格式导出的数据，其再分发与蒸馏权限取决于原始数据、模型和服务的适用条款。
