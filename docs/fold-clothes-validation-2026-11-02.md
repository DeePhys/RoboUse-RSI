# RoboDojo 叠衣服：新架构短轨迹验证

日期：2026-11-02。任务为 `fold_clothes`，同一 `seed=0 / layout=0`，各运行一条轨迹。两条进程均正常退出；直控得分 0，Pi0.5 加监督得分 20/100，均未完成整个任务。监督轨迹没有触发干预。

## 结果概览

| 路径 | 实际步数 | LLM 调用 | 官方分数（100 分制） | 完整成功 | 实际干预 |
| --- | ---: | ---: | ---: | --- | ---: |
| LLM 直控 | 200 | 25 次动作生成 | 0 | 否 | 不启用独立监督 |
| Pi0.5 + LLM 监督 | 200 | 20 次筛查 | 20 | 否 | 0 次 |

本次走通了新架构下的直控、策略推理、在线筛查、记忆记录、评分和可视化路径。**监督轨迹没有进入专家判定、接管、修复和交回分支，因此这几个分支未被本次真实轨迹验证。**

## 配置

| 项目 | LLM 直控 | 策略执行与 LLM 监督 |
| --- | --- | --- |
| 执行动作 | `gpt-6-astra` 经 Codex 生成末端增量动作 | 本地 `pi05_flash`，RoboDojo step50000 权重 |
| LLM 设置 | `xhigh`，0-shot | 筛查与判定均为 `gpt-6-astra / xhigh` |
| 动作批次 | 最多 10 步，控制器可提前截断 | Pi0.5 每批 10 步，每个监督窗口 1 批 |
| 流程 | OpenRSI ICL runtime、通用记忆与模型/benchmark 接口 | `window_supervision`，每窗口筛查，修复后复核 |
| 记忆 | `anchored`，采样容量 25 | 交互记忆，监督提示读取近期摘要 |
| 仿真 | Python 3.11 / Isaac Sim 5.1 | 同左 |
| 步数上限 | 200 | 200，包含修复动作 |

RoboDojo 此任务原生上限为 500 步，本次将上限收紧到 200 步。这是两条运行路径的功能与效果短测，不能据此估计完整任务成功率或判断哪种方法整体更好。动作和监督判定由在线模型生成，成功状态由 benchmark 判定。

## 直控结果

- 实际执行 **200 步**，**25 次模型调用**；进程正常退出。
- 官方得分 **0**，`success=false`。
- **5 次 IK 连续性拦截、1 次跟踪误差中断**；模型接收真实的零步或部分执行回执后继续规划。
- 模型依次尝试接近袖口、夹持并向内折袖、重新抓取衣摆和向肩部提拉。实际画面中衣服被收拢、产生褶皱，但没有达到评分条件。后期模型多次无法确认衣摆跟随夹爪，说明生成折叠计划不等于建立有效夹持。
- 模型请求累计耗时约 **57.7 分钟**；这是推理耗时，不是仿真动作时长。

直控三视角视频（本地历史产物：`runs/fold-clothes-architecture-20261102/direct/visualization/episode-1-three-cameras-slow.mp4`） · 关键帧（本地历史产物：`runs/fold-clothes-architecture-20261102/direct/visualization/episode-1-keyframes.jpg`） · 机器可读汇总（本地历史产物：`runs/fold-clothes-architecture-20261102/direct/summary.json`）

## 监督结果

- 实际执行 **200 步**，共 **20 个策略窗口**；进程正常退出。
- 官方汇总得分 **20/100**，`success=false`，达到双袖内折的部分评分阶段，尚未满足完整折叠与成功判定条件。原生结果中的逐布局 `details["0"].score=0.2` 是归一化数值，与汇总 `score=20.0` 对应。
- **20 次在线筛查、0 次专家判定、0 次干预、0 次修复后复核**；交互记忆导出包含 20 个单元。
- 风险评分全部为 **1–3**，未达到“连续两次 ≥7”的升级条件。没有人为提高风险或注入修复计划。
- 结束原因为 `benchmark_terminal`；本次把环境上限设为 200 步，终止本身不表示任务成功，也不表示 LLM 主动判定停止。

实际画面中，Pi0.5 依次处理左右袖口，得到可计分的部分折叠。筛查多将局部动作解释为抓取或折叠准备，允许继续执行。这条记录说明监督链路可以运行；它不能证明监控在真实失败时能及时升级，也不能说明干预能提高叠衣服成功率。

监督三视角视频（本地历史产物：`runs/fold-clothes-architecture-20261102/supervised/visualization/three-cameras.mp4`） · 关键帧（本地历史产物：`runs/fold-clothes-architecture-20261102/supervised/visualization/keyframes.jpg`） · 筛查曲线（本地历史产物：`runs/fold-clothes-architecture-20261102/supervised/visualization/screening.png`） · 机器可读汇总（本地历史产物：`runs/fold-clothes-architecture-20261102/supervised/summary.json`）

## 本次发现与修复

1. 本机 RoboDojo 已安装的兼容补丁仍引用旧的 `openrsi.services / detection / benchmark` 路径。已将四处导入同步到新目录，并同步 `benchmark-dependencies.json` 的文件哈希；补丁反向检查和依赖校验通过。
2. Pi0.5 加载器在重构中遗漏了 FlashVLA 预处理器的注册导入，导致 checkpoint 预处理流程加载失败。已恢复必要的副作用导入并标注 lint 例外；随后模型严格加载和实际推理成功。
3. Isaac Sim 6 已移除 `SingleClothPrim`。首次尝试在创建衣服时失败，尚未进入模型动作执行。已新建独立 `.venvs/robodojo-cloth`，安装 Isaac Sim 5.1，并验证 3 路相机、10 个采样时刻，共 30 帧有效 RGB。安装方法与依赖文件见[环境指南](../environment/README.md#robodojo-布料环境)。

相关架构、工作流、监督、后端和 IK 执行检查 **63 项通过**；模型加载器静态检查通过。安装脚本、依赖输入、版本覆盖与解析快照均保存在 `environment/`。

## 本地记录

| 内容 | 路径 |
| --- | --- |
| 实验根目录 | `runs/fold-clothes-architecture-20261102/` |
| 两条轨迹启动命令与进程退出状态 | `trial-status.json` |
| 直控完整输入、动作、回执与记忆日志 | `direct/` 下带时间戳的运行目录 |
| 监督配置 | `supervised/policy.json`、`supervised/reviewer.json`、`supervised/run.json` |
| 在线筛查、判定、修复及记忆 | `supervised/trajectory/supervision/` |
| 已测试源码哈希 | `source-manifest.json` |
| 独立环境包版本 | `cloth-environment.txt` |
| 初次启动问题 | `startup-failures/`、`sim6-incompatible/` |

`runs/` 被 Git 忽略，以上视频和详细记录保存在本机。视频由已保存的观测帧生成，播放时长不代表模型推理或真实墙钟耗时。
