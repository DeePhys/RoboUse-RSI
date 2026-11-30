# HexaShell：机器人 API 与持久 cells

**Preview 论文：** [arXiv:2610.23479](https://arxiv.org/abs/2610.23479) · **原始代码：** [HexaFuture/HexaShell](https://github.com/HexaFuture/HexaShell) · **许可与适配：** [来源说明](#来源与实现范围)

已测冻结 shell 工具及 `f565248` 修复后 RoboDojo 复测入口见
[固定版本基线](../../../docs/reference-baselines.md)。本页介绍合并版的公共组件实现。

`hexa_shell` 让模型通过明确的机器人 API 编写 Python 控制程序。执行器保留跨 cell 状态，返回感知、运动回执和请求图片；上下文组件控制保留哪些图像。默认不加载已有任务 skill，也不自动生成并发布新 skill。

## 准备与运行

需要 RoboDojo ARX X5 仿真、独立策略解释器、SAM3 权重与机器人几何资产。模型默认使用本机已登录的 Codex，也可配置 HTTP 服务。

```bash
python -m pip install -e '.[runtime,hexashell]'
robouse-rsi assets download --manifest assets/manifests/robodojo_robot_geometry.json --destination data/robot_models/robodojo-x5 --receipt data/robot_models/robodojo-x5/download.json
robouse-rsi methods run hexa_shell --dry-run
robouse-rsi methods run hexa_shell
```

运行前修改 [runtime.yaml](runtime.yaml) 的策略解释器、SAM3 路径与模型通道；在策略环境中安装相应依赖。仿真与模型部署见[环境指南](../../../environment/README.md)。导入检查可用 `robouse-rsi hexashell --check`，任务可通过底层入口的 `--task` 选择。

## 配置入口

| 内容 | [components.yaml](components.yaml) 中的位置（另注除外） |
| --- | --- |
| 工作流 | [settings.yaml](settings.yaml) 中的 `components.loop.workflow` |
| 角色与工具使用指导 | `components.coder.execution.system_prompt_files` |
| 启用的 API | `components.code_policy.execution.robot_api` |
| 图片窗口 | `components.images.execution.images_max/images_low` |
| 模型轮次和总时间 | `components.code_policy.execution.max_turns/max_wall_seconds` |

Prompt 分为 [rules](prompts/rules.md)、[world](prompts/world.md)、[api](prompts/api.md)、[perception](prompts/perception.md)、[actions](prompts/actions.md)、[verification](prompts/verification.md)。`{{robot_api}}` 从实际注册的接口生成；未开放的 API 在宿主派发前拒绝。新增名字还必须实现对应代理、宿主和结果契约。

## 机器人 API

| 接口 | 用途 |
| --- | --- |
| `goto / gripper / home / wait` | 运动、夹爪、回位与等待 |
| `find / measure` | 分割候选、多视角尺寸与位置估计、对象跟踪 |
| `to_world / to_pixel` | 公开图像与几何坐标转换 |
| `state / image / look / camera` | 机器人状态、图片反馈、可视化与相机信息 |

模型顶层调用 `python` 或 `finish`；一个 cell 内可多次调用 `robot.*`。`goto(dry_run=True)` 只检查可达性与路径。无法执行、受阻或掉落分别通过 `NotExecuted / Blocked / Dropped` 中断当前 cell，模型可据此重新观察与调整。

## 图像与技能文本

初始图像固定保留，超出窗口时移除较早的非固定图片并留下文字占位；完整图片与调用证据仍保存在记录中。图像数量和字节限制由执行配置控制，固定图片不会被悄悄删除来满足预算。

可选 `skill_file` 指向显式选择的文本指导，`score_file` 指向显式提供的评分说明；二者记录来源与 SHA-256。不会按任务名自动检索历史 runs。由运行证据总结的草稿应先检查内容，再在下一次运行显式选用；保存文本不等于获得可执行技能进化。

## 扩展与记录

共享流程在 `orchestration/workflows/robot_cells.py`，执行装配在 `execution/code/cells/`，API 在 `execution/tools/robot_cells.py`，运动和感知在 `robotics/`，图像窗口在 `memory/context/image_window.py`。方法只配置这些能力。

`robouse-rsi ui` 展示每个 cell 的代码、输出、异常、API 调用及控制区间。请求的图片与最终提交给模型的图片分别记录。`finish` 表示停止尝试，任务成功由 benchmark 判定。

## Shell 模式

另一个入口由外部 coding agent 管理 shell、文件和工具循环：

```bash
robouse-rsi hexashell --mode shell --config "${ROBOUSE_RSI_ASSETS}/robouse_rsi/config/hexashell.example.json" --task general_pickup
```

它需要 Codex CLI 和 bubblewrap，通过 `robo` 命令访问机器人；与持久 Python namespace 的 cells 协议不同。SDK 内部完整模型上下文不可见时，不将公开会话事件当作完整训练对话。任务专用工具包须显式下载并配置 `source_root`。

当前 cells 适配针对 RoboDojo ARX X5，其他 benchmark 需要对应控制和标定适配。[来源与许可](../../../THIRD_PARTY_NOTICES.md#hexashell)

## 来源与实现范围

| 项目 | 说明 |
| --- | --- |
| 参考版本 | 通用 cells：[`e0190ddb7579`](https://github.com/HexaFuture/HexaShell/tree/e0190ddb757955131578e9f9071f4ee8e7113f7a)；旧 shell 工具：[`d1a2a24dc4c5`](https://github.com/HexaFuture/HexaShell/tree/d1a2a24dc4c528a652b359fd689398530ef941d8) |
| RoboUse-RSI 实现 | 迁入并适配通用机器人 API、感知、运动和图像窗口；旧 shell 使用单独入口及可选外部工具包，不包含原版完整工具进化循环 |
| 许可 | [Apache-2.0](../../../LICENSE) · [第三方归属](../../../THIRD_PARTY_NOTICES.md#hexashell) · [上游通知](../../../NOTICE) · [来源与文件映射](../../../docs/provenance/integration-sources.json) |

使用本方法开展研究时请引用对应工作并注明版本。通用 cells 与榜单 Preview 不视为同一配置，任务 skill 和历史运行记录不随核心代码提供。
