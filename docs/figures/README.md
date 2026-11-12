# 架构图

[SVG](openrsi-architecture.svg) 用于 GitHub 首页与矢量编辑；[PNG](openrsi-architecture.png) 为 3200 × 2000 的演示图；[PDF](openrsi-architecture.pdf) 用于汇报与排版。三份图均由同一份[脚本](render_architecture.py)生成。

## 内容与边界

- 上方：Methods/预设、配置、CLI 和实验 UI。
- 中间：Orchestration、Memory、Execution、Evaluation 四个完整子系统。
- 下方：公共 Robotics 能力，以及 Runtime、Integrations、Core/配置设施。

这是能力与数据流概览，不是 Python 导入图。图中的概念连接不承诺任意工作流可与任意环境组合，也不表示已经完成全部论文的复现。准确的模块边界见[代码架构](../../openrsi/README.md)，功能状态见[支持清单](../capabilities.md)。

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

SVG 内嵌图形和样式，无外部字体、图片或网络请求。图标、机器人示意、配色和版式由本项目绘制。

## 视觉参考

参考 [RLinf 概览](https://github.com/RLinf/RLinf)的分层结构与 [RPent 框架图](https://github.com/RLinf/RPent)的智能体、接口、环境分区。只借鉴信息组织方式，没有复制其 Logo、图标、图片或 SVG 代码；图中的功能按 OpenRSI 实现重新组织。
