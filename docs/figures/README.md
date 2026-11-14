# 架构图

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
