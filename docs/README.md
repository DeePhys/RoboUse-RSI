# OpenRSI 文档

OpenRSI 为机器人 Agent 和自我改进方法提供组件装配、执行、记忆、评估与实验记录。下面按使用目的组织文档；所有命令默认从仓库根目录运行。

## 开始使用

| 任务 | 文档 |
| --- | --- |
| 了解项目、预览一个方法 | [项目首页](../README.md) |
| 安装仿真和模型环境 | [环境准备](../environment/README.md) |
| 运行八个参考方法或创建自己的方法 | [方法指南](../openrsi/methods/README.md) |
| 查看模型输入、动作、代码和任务结果 | [检查实验](experiment-inspection.md) · [UI 操作](../openrsi/ui/README.md) |

## 配置实验

| 任务 | 文档 |
| --- | --- |
| 选择功能组件与 Code / Model 实现 | [功能组合](functional-composition.md) |
| 改 Prompt、历史选择、监督或探索设置 | [按功能修改的配置示例](../openrsi/methods/examples/README.md) |
| 用 YAML 启动命令 | [启动配置](../openrsi/config/launch/README.md) · [CLI](../openrsi/cli/README.md) |
| 配置模型、服务与角色 | [服务与角色](../openrsi/runtime/services/README.md) |
| 运行 RoboDojo 原生工具、Pi0.5 和 SAM3 | [原生工具环境](native-tool-setup.md) |
| 配置 LIBERO-PRO | [LIBERO-PRO](libero-pro.md) |
| 多次探索、冻结经验与独立测试 | [研究流程](research-workflows.md) |
| 共享推理服务并比较吞吐 | [推理服务复用](inference-acceleration.md) |
| 在 UI 中启动预定义实验 | [UI 启动配置](ui-experiment-launch.md) |

## 数据与示例

- [记录格式](../openrsi/runtime/RECORDING.md)：调用、附件、实际动作与任务结果。
- [训练数据](../openrsi/runtime/DATASETS.md)：ShareGPT 和两类 LeRobot 数据的筛选、读取与导出。
- [微调示例](finetuning.md)：使用导出的图文对话训练 LoRA。
- [记忆选择示例](examples/memory-selection.md)：完整历史如何转换为模型实际接收的 anchor/GAP 上下文。
- [机器人控制案例](examples/robot-control.md)：用视频与事件理解直接控制和监督干预。

## 开发

[代码架构](../openrsi/README.md)介绍子系统职责和依赖；[开发规范](../CONTRIBUTING.md)说明接口、代码和文档要求。各子系统 README 提供本模块的使用方式、扩展入口及限制。方法的模型与环境要求写在对应指南中，实验结果从运行记录读取。
