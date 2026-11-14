# 架构图

## 论文中的两种视角

Introduction 的功能概览解释系统提供什么能力，Method 的系统架构解释这些能力如何通过代码抽象和运行机制实现。两张图应相互补充。

| 位置 | 图的内容 | 文件 |
| --- | --- | --- |
| Introduction | 五类功能职责及其关系，说明组合和复用的目的 | [功能概览](openrsi-architecture.svg) |
| Method / System Design | 方法定义、接口与组件装配、工作流、运行协议、状态及实验记录 | [系统架构](openrsi-system-design-v6.png) |

Method 图以公共接口和运行对象为主体，不按目录重新罗列五类功能。实线表示运行时调用或数据传递，点线表示装配绑定，虚线表示实验证据记录。左侧接口举例对应通用 Agent 扩展入口；动作对话、代码会话和监督后端保留各自的接口及会话约束。图中的运行协议是可用机制，不能理解为固定流水线；状态存储也不等于所有后端使用同一种历史格式。

英文图注：*OpenRSI system architecture. Method specifications select implementations and bind responsibilities through explicit interfaces. Workflows control execution through protocol-specific runners, while state stores manage interaction history and reusable knowledge. Shared services connect external models and environments, and experiment records preserve calls, execution receipts, and outcomes.*

信息组织参考 [RLinf 论文图 4](https://arxiv.org/pdf/2509.15965)的编程接口、运行抽象与执行机制表达；图中内容依据 OpenRSI 代码重新组织，不包含 RLinf 的调度和分布式 Worker 机制。图片由内置 imagegen 生成，最后校正服务到记录器的证据箭头；[生成与修订提示词](openrsi-system-design.prompt.txt)随图保存。

[当前版](openrsi-system-design-v6.png) 已用于[首页 README](../../README.md#代码架构)。它统一标题栏、面板底色和边框配色，减轻多次图像编辑产生的斑驳与渐变，通过容器嵌套和明暗对比突出运行机制：方法定义与装配位于顶部，接口、工作流、状态和运行协议组成中间的主体，共享设施在其下方。接口、工作流和状态三个面板采用约 5:3:2 的宽度比例，保持等高与标题对齐；接口面板内部将 API 列表和实现说明分成两列，避免文字拥挤。实验记录采用底部横向通栏，运行协议和运行服务的证据沿右侧虚线汇入。深色标题表示父级区域，白色卡片表示内部对象；四种运行协议保持并列。这些区域是阅读分组，不额外规定软件分层或执行阶段，记录通栏也不表示执行的最后一步。图片由内置 imagegen 编辑生成，[编辑提示词](openrsi-system-design-v6.prompt.txt)随图保存。

保留的参照版本：[初版](openrsi-system-design.png)、[配色调整版](openrsi-system-design-v2.png)、[侧栏版](openrsi-system-design-v3.png)、[通栏版](openrsi-system-design-v4.png)、[布局调整版](openrsi-system-design-v5.png)。各版的编辑提示词保存在同名 `.prompt.txt` 文件中。

## 代码架构与方法装配

[代码架构图](openrsi-code-architecture.png) 展示方法定义如何通过接口装配公共能力。上方为配置、提示词与可选扩展；左侧为拥有各自接口、实现和状态的能力子系统；右侧以一个模型同时承担规划和动作生成为例，展示职责与组件实例的关系；底部为共享机器人能力、运行设施和外部接入。

右侧是局部组合示例，不要求每个方法采用同一流程。底部连接表示共用设施，不是 Python 导入关系；组件能否替换仍取决于接口和运行协议。这一版适合与功能概览配合介绍代码架构。

图片由内置 imagegen 生成，最终[提示词](openrsi-code-architecture.prompt.txt)随图保存。

## 方法组合与机制比较

[宣发图](openrsi-composition.png) 用于 GitHub 首页、项目介绍与演示。左侧以 RoboICL、PyRUA-Lean、HarnessVLA 的局部结构展示公共能力的不同组合；右侧以通用 Agent 的上下文选择为例，展示固定实验条件下替换机制的方式。底部说明共用服务、环境与实验记录。

这是设计示意，不是完整调用图或实验结果。右侧的上下文替换示例使用通用 Agent 接口，不表示可直接给左侧所有方法切换同一个选择器。示意 UI 不是真实界面截图。

图片由内置 imagegen 生成，最终[提示词](openrsi-composition.prompt.txt)随图保存；它不由下面的 SVG 脚本生成。

## 功能概览

[SVG](openrsi-architecture.svg) 用于 GitHub 首页与矢量编辑；[PNG](openrsi-architecture.png) 为 3200 × 1800 的演示图；[PDF](openrsi-architecture.pdf) 用于汇报与排版。三份图均由同一份[脚本](render_architecture.py)生成。

## 内容与边界

- 上方：方法通过配置与 Prompt 选择组件、职责绑定及通信协议。
- 中间：Orchestration、Context、Execution、Evaluation、Learning 五类功能。Context 对应 `memory/`；Learning 对应独立的 `learning/`。
- 下方：共享 Robotics、Runtime、Integrations，以及可检查的模型输入输出、执行反馈和实验结果。

组件可以使用 Code 或 Model 实现，同一个组件可以承担多类职责。五个功能框不表示必须创建五个 Agent，也不规定运行顺序；方法决定实际工作流。

这是首页的功能与架构概览，不是完整目录或 Python 导入图。Core、配置和 CLI 等辅助目录见[代码架构](../../openrsi/README.md)；具体组合的兼容要求见[功能组合](../functional-composition.md)，方法设置与使用范围见[方法指南](../../openrsi/methods/README.md)。

## 重新生成

仅生成 SVG 无需额外依赖：

```bash
python docs/figures/render_architecture.py --svg-only
```

在独立制图环境安装 CairoSVG 后，可一次生成三种格式；制图依赖无需加入模型或仿真环境：

```bash
python -m pip install cairosvg
python docs/figures/render_architecture.py
```

SVG 使用本机字体，图形和样式均内嵌，无外部图片或网络请求。配色和版式由本项目绘制。

## 视觉参考

参考 [RLinf 概览](https://github.com/RLinf/RLinf)的分层结构与 [RPent 框架图](https://github.com/RLinf/RPent)的智能体、接口、环境分区。只借鉴信息组织方式，没有复制其 Logo、图标、图片或 SVG 代码；图中的功能按 OpenRSI 实现重新组织。
