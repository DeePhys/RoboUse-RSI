# HexaShell / PyRUA-Lean 合并说明

将 `user/zhanxch/v02_add_HexaShell_pyRUA-lean`（`9cdcb04`）的新增能力整合到当前 OpenRSI 架构。公开方法归入 OpenRSI，只把 benchmark 和模型保留为外部依赖；没有引入两个方法项目的 Git 子模块，也不保留上游 transcript 的读写兼容层。

| 能力 | 当前实现 |
| --- | --- |
| Shell 工具执行 | `shell_commands` 流程；持续模型会话、命令参数校验、次数与时间预算、重放拒绝 |
| 任务工具和 recipe | `components/tools/shell_recipes` 与 `config/shell_profiles`；34 个非 Open 任务配置及其 helper 依赖 |
| Python cells | `native_policy` 协调流程；独立策略进程、跨轮变量、python/finish、按需图像反馈 |
| 感知与动作 | RGB 几何、X5 运动学与原语归组件层；SAM3 归模型适配层；两种方法都经 RoboDojoCodec 记录实际控制 |
| 数据与 UI | 统一调用 JSON、附件、三视图预览及集中训练导出；Shell 会话明确标注上下文不可完整观察 |
| 评分 | 原生 benchmark 判定并核对报告/layout；模型自述、规划成功不能覆盖环境判定；异常不冒充任务失败 |

## 架构边界

```text
CLI / config
    ↓
runtime：启动、预算、进程、记录
    ↔ methods：shell_commands / native_policy / code_dialogue
    ↔ components：任务工具 / cells / 感知 / IK / 提示
    ↔ integrations：Codex CLI / HTTP / SAM3 / RoboDojo
    ↓
统一实验记录 → UI / 分析 / ShareGPT 与 LeRobot v3
```

没有新增与现有架构并行的“第三方方法运行层”。参考方法名称用于 CLI 预设和来源标识；循环、能力与外部连接仍分别归属已有层级。RoboDojo 源码及其兼容处理保持原有方案。

## 验证

- 完整回归：**915 项通过，另有 6 个 subtest 通过**。最后的默认资源路径和 HTTP 错误记录调整后，相关 CLI、方法、架构及 UI 测试 **104 项通过**。
- 工具链：34 个 profile 全部可加载；覆盖只读命令、IK 预算估算、部分动作执行、重复命令、超时与评分报告不一致。
- Python cells：用明确替身模型、SAM3 和环境验证持久变量、图像反馈、HTTP 请求/响应、原语、策略子进程及清理。导出的 ShareGPT 样本保留工具调用；LeRobot v3 包含三路视频、25 Hz 与逐步动作对齐。
- 真实仿真：两种 CLI 入口分别在 RoboDojo `fold_clothes / seed 0 / layout 0` 完成 capture-only，Isaac Sim 5.1 正常启动、采集三路 RGB 并退出；未调用模型、SAM3 或执行动作，没有任务成功评分。
- 打包：wheel 中包含全部任务实现、手册、配置和许可证；脱离源码目录可加载 34 个 profile 与 cells。

接口测试中的替身输出不计为真实模型服务接通。此次尚未进行两种方法的真实模型完整任务验收，也不声称复现论文成功率。HexaShell 未公开的 server/工具演化，以及依赖额外接口的八个 Open 任务，不在支持范围；PyRUA-RSI 离线程序、自进化与其他 benchmark 后端未纳入本预设。

## 使用与来源

- [Shell 工具流程](hexashell.md)：安装、配置、检查和运行。
- [Python cells 流程](pyrualean.md)：独立环境、SAM3、HTTP 模型及运行。
- [实验记录与 UI](experiment-recording-and-ui-brief.md)：共用的存储和展示方式。
- [来源清单](../licenses/integration-sources.json)：固定上游版本、原许可证哈希、归属文件与 NOTICE。两项目 Apache-2.0 原文保留；PyRUA-Lean 的 RPent 归属说明保留，没有带入 RoboColiseum/GenieSim 的 MPL 资产。
