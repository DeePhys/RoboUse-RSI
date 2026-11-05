# Shell 工具控制（HexaShell 参考预设）

模型在持续的 shell 会话中使用 `robo` 命令，读取 RGB 和本体状态，再调用运动工具完成任务。预设命令为 `openrsi hexashell`，流程注册名为 **`shell_commands`**。

通用命令流程、工具协议和运动计算由 OpenRSI 实现；任务专用工具、手册和 recipe 放在可选的 OpenRSI 任务扩展包中，核心安装包不包含这些文件。运行不需要 HexaShell 子模块。来源为 [HexaShell d1a2a24](https://github.com/HexaFuture/HexaShell/tree/d1a2a24dc4c528a652b359fd689398530ef941d8)，Apache-2.0 原文与修改说明见 [许可证](../licenses/HexaShell-Apache-2.0.txt)、[NOTICE](../licenses/HexaShell-NOTICE.txt)。上游未公开的 server、agent 容器和工具演化循环不在本次范围内。

## 快速开始

先按 [环境指南](../environment/README.md) 准备 RoboDojo 与任务资产。工具在仿真进程执行，控制端和仿真解释器均需安装 `.[runtime,hexashell]`。叠衣服使用兼容的 Isaac Sim 5.1 环境；通过 OpenRSI 环境适配处理版本问题，不修改 benchmark 源码。

模型侧需要 Linux、bubblewrap、Codex CLI 和本机有效登录。模型工具只能访问隔离工作目录和公开观测。配置见 [hexashell.example.json](../openrsi/config/hexashell.example.json)；默认只加载九个通用命令，`source_root` 为空；外部任务工具需显式配置，路径相对配置文件解析。

```bash
python -m pip install -e '.[runtime,hexashell]'
.venvs/robodojo-cloth/bin/python -m pip install -e '.[runtime,hexashell]'

# 不启动仿真；检查配置与本地工具加载
python -m openrsi hexashell --task fold_clothes --dry-run
python -m openrsi hexashell --task fold_clothes --check

# 仅采集初始观测，不调用模型和动作，不产生任务评分
python -m openrsi hexashell --task fold_clothes --capture-only \
  --sim-python .venvs/robodojo-cloth/bin/python --data-root data/robodojo

# 启动一条模型控制轨迹；--max-steps 可收紧原生动作预算
python -m openrsi hexashell --task fold_clothes --seed 0 --layout 0 \
  --sim-python .venvs/robodojo-cloth/bin/python --data-root data/robodojo

python -m openrsi launch --config openrsi/config/launch/hexashell.yaml --dry-run
```

默认采用统一实验命名；`--output` 可指定一个尚不存在的目录。`--variant random` 复用基础任务的工具。通用命令不使用任务专用 profile；这只说明接口可用，不代表所有任务已完成验收。外部参考包提供 34 个非 Open 任务 profile，其八个 Open 任务扩展仍不支持。

## 可选的含先验参考包

默认不需要下载。若明确要运行带任务解法的对照方案，可先执行 `python -m openrsi assets task-pack robodojo-shell`，再将输出目录填入配置的 `source_root`。需要其 recipe 和旧运行笔记时，还须设置 `use_reference_notes: true`；默认值为 false。运行记录保留选择和实际模型输入，见[经验边界](experience-boundary.md)。

`assets task-pack` 只在显式执行时准备资源，运行实验不会自动下载。版本和内容哈希固定在 `config/assets/task-packs.json`；下载后校验，缺失或被修改时拒绝加载。约 5.3 MB、551 个文件包含 34 个任务的工具与文档以及许可证，不含模型或仿真资产。

源码安装默认保存到 `data/task-packs/robodojo-shell/<revision>/`，普通安装保存到用户缓存 `~/.cache/openrsi/task-packs/`（遵守 `XDG_CACHE_HOME`）。可用 `OPENRSI_TASK_PACK_ROOT` 统一改变缓存根目录；单独使用 `--destination` 时，运行配置的 `source_root` 也需指向该目录。

准备过程优先读取本地 Git 中的固定版本；没有时通过 Git 下载 OpenRSI 的指定提交，只导出声明的任务文件，临时仓库随后删除。默认禁用代理，可用 `--allow-proxy` 改变。仓库需要认证时使用已有 Git 凭据或 `gh auth login`；不会要求把密钥写进配置。也可通过 `--source-repo` 指定已有仓库离线准备。Git 历史用于回溯，首次安装建议使用主 README 的浅克隆命令。

自行修改工具时，复制扩展包到自定义目录并移除 `pack.json`，用 `source_root` 显式选择；此时标记为自定义来源，不再声称是校验过的固定版本。改动仍需遵守随附许可证。

## 数据流与扩展位置

```text
shell_commands 流程 → Codex shell 会话 → robo 命令
  → 参数与预算校验 → 任务工具 / 运动计算
  → RoboDojoCodec → 原生关节控制 → 观测与命令反馈
```

| 职责 | 位置 |
| --- | --- |
| 循环、结束顺序 | `methods/workflows/shell_commands.py` |
| 命令调度、去重、墙钟与次数预算 | `runtime/hexashell.py` |
| 工具注册、参数校验 | `components/tools/shell_registry.py` |
| 运动计算 | `components/actions/shell_motion/` |
| 任务工具、说明、工具清单、recipe | 可选任务扩展包的 `tasks/`、`tools/`、`recipes/`；不在核心包内 |
| 仿真 API 适配 | `integrations/benchmarks/control/shell_episode.py` |
| 模型进程与公开事件 | `integrations/providers/codex_shell.py` |

保留公开方法的 60 次计预算命令、25 Hz 控制和原生动作上限。只读命令不能执行动作；非法调用未产生动作时不扣运动预算；已经发生的动作不会因后续错误抹去。轨迹估算包含运动、夹爪、回位与稳定时间，仅作为保守预算，真实计数以 benchmark 为准。

## 记录与验收边界

两种新预设都使用 [统一记录与 UI](experiment-recording-and-ui-brief.md)：根目录 `manifest.json / config.yaml / result.json`，回合内按 `llm / policy / benchmark / runtime` 分类，附件放在 `artifacts/`，预览放在 `media/`，进程诊断放在 `diagnostics/`。具体目录按实际数据按需生成，不再保留平行的 `actions.jsonl` 或上游 transcript。机器人三视图、逐步状态与动作经共享 recorder 保存，训练导出遵守同一质量筛选。

Codex shell 仅暴露公开 SDK 事件，不提供每次内部请求的完整输入输出。因此保存会话提示、公开事件和可用用量，标注 `training_eligible: false`，不伪造完整对话训练样本。用量缺失保持未知。

任务成功只取原生评分。模型声称成功、工具规划成功和 capture 成功均不等于任务成功；服务错误、超时或评分报告不一致记录为基础设施异常。模型 shell 的原始诊断保留，临时执行文件在收尾后清理。

```bash
python -m pytest tests/test_hexashell_adapter.py tests/test_hexashell_workflow.py -q
```

接口测试使用替身环境；34 个 profile 加载通过不代表 34 个任务物理成功。旧验证记录可从 Git 历史查阅，不随源码预置；旧结果不作为当前默认无任务先验配置的运行成绩。
