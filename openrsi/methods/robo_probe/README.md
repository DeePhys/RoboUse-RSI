# RoboProbe：模型直接生成控制目标

`robo_probe` 让视觉语言模型根据观测和执行反馈生成关节或末端目标。共享运动控制器完成校验、路径规划与实际执行，再把到达、拒绝或错误信息交给模型。默认使用末端目标模式。

## 准备与运行

准备 RoboDojo、任务资产、支持的仿真解释器和模型服务。HTTP 模型调用还需要在实际调用模型的解释器中安装 motion 可选依赖；Codex 接入使用本机登录的命令行服务。

```bash
python -m pip install -e '.[runtime,motion]'
python -m openrsi methods run robo_probe --dry-run
python -m openrsi methods run robo_probe
```

模型与仿真部署见[环境指南](../../../environment/README.md)。HTTP 使用 `L3_INSPECT_BASE_URL`、`L3_INSPECT_API_KEY_ENV` 等设置；Codex 使用 `L3_INSPECT_TRANSPORT=codex`。密钥通过所指向的环境变量提供，不写入方法配置。

## 修改配置

| 内容 | 位置 |
| --- | --- |
| `eef` / `joint`、资产和输出目录 | [settings.yaml](settings.yaml) 的 `runner.mode/data_root/output` |
| 任务、评估维度、布局列表 | [runtime.yaml](runtime.yaml) 的 `tasks[].name/dimension/layouts` |
| 保留／跳过历史、保留最新交互 | `components.history.memory.keep/skip/retain_latest` |
| 关节／末端策略实现 | `components.policy.execution.policy_factories` |
| Prompt 文档 | `components.policy.execution.prompt_files` |

[context_indices.yaml](../examples/context_indices.yaml) 展示如何保留第 0、3、6 条交互，再跳过第 3 条并保留最新记录。该选择器按交互索引工作；RoboICL anchor 按物理控制区间工作，两者接口不同。

若需直接设置短测预算，可使用底层入口：

```bash
python -m openrsi evaluate motion --mode eef --data-root data/robodojo --output runs/motion-example --max-steps 20 --dry-run
```

检查预览后去掉 `--dry-run` 执行。`--sim-python` 可显式选择仿真解释器，完整任务列表由 `--manifest` 提供。

## 修改 Prompt 与控制逻辑

[prompts/eef.md](prompts/eef.md) 和 [prompts/joint.md](prompts/joint.md) 是主指令；任务补充文档由 `prompt_rendering.py` 按配置选择。工具 schema、坐标与限幅说明来自实际执行接口。

[policy/eef.py](policy/eef.py) 与 [policy/joint.py](policy/joint.py) 定义目标生成协议，[memory.py](memory.py) 定义方法的历史选择。运动目标编译在 `robotics/motion/`，宿主和真实执行在 `runtime/hosts/motion/`。修改模型选择目标的方式放在方法中，修改机器人可达性与控制约束放在对应公共模块。

## 执行和记录

关节目标经过插值，末端目标经过位姿转换、路径规划、重采样与双臂同步。它们与 RoboICL 的逐步末端增量控制不同，实验中应明确动作表示。

近期图像窗口可以省略早期普通观测图片，同时保留文本和工具回执。拒绝动作保存原因，但不生成未发生的机器人控制帧。结束原因、实际步数和原生评分分别保存。

```bash
python -m openrsi ui runs
```

在 LLM 中查看目标，在 Runtime/Benchmark 中核对规划、实际运动和反馈。任务成功以原生评分为准；一次目标到达不等于整个任务完成。

[来源与修改说明](../../../licenses/RoboProbe-NOTICE.txt) · [Memory](../../memory/README.md) · [方法扩展](../README.md)
