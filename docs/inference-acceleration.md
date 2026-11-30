# 共享策略服务与并发评测

RoboUse-RSI 通过 [RoboScope Kit](https://github.com/MINT-SJTU/RoboScope-Kit) 复用策略进程，并以有界队列调度多个实验。本指南介绍安装、比较配置和报告含义；测量对象是模型生命周期、传输与端到端吞吐，不是模型内核、量化或精度变化。

## 安装

需要已配置好的控制器、策略和 RoboDojo 仿真环境，见 [环境安装](../environment/README.md)。集成固定使用 `roboscope-kit==0.8.0b33`，源码回退版本为 `9174d1b6fb557c0285deb4b3d7d28cc66e2f4ba4` 下的 `packages/roboscope-kit`。

从项目根目录，为实际导入集成的各解释器安装：

```bash
bash environment/setup-roboscope.sh
bash environment/setup-roboscope.sh .venvs/reference-policy/bin/python
ROBOUSE_RSI_SETUP_NATIVE_FFMPEG=1 bash environment/setup-roboscope.sh .venvs/robodojo/bin/python
```

默认使用 `.venv/bin/python`。脚本要求已有虚拟环境，以 `--no-deps` 安装 Kit，仅在缺少时补装 MessagePack，并检查 Torch、torchvision、NumPy、Triton 和 NVIDIA 包版本没有改变。FFmpeg 选项仅在缺少可执行文件时链接已有的 `imageio-ffmpeg` 二进制。

RoboUse-RSI 保留自己的 RoboDojo 宿主与原生评分；安装此传输组件不等于安装上游 Kit 的 benchmark runner，也不会应用其仿真器补丁。

## 比较的含义

两组都使用相同 Kit RPC、策略权重和方法设置：

| 条件 | 调度 | 策略生命周期 |
| --- | --- | --- |
| `off` | 逐条串行 | 每条需要 VLA 的实验启动自己的策略服务 |
| `on` | 有界并发 | 每个方法阶段共享一个 Pi0.5 服务 |
| `compare` | 两组配对，方法之间交替组别顺序 | 分别采用上述设置 |

因此比较的是共享模型与并发调度的组合效果，不是 Kit RPC 相对旧传输的单因素比较。`workers`、`policy_workers` 和 `sam3_workers` 限制实际并发；若显存只允许一个仿真器，就不能声称获得仿真重叠收益。

共享策略不共享 episode 状态。任务指令、随机状态、reset 和请求身份仍按调用者隔离，同一 episode 内的动作不能乱序。批量请求接口本身也不证明模型进行了向量化推理。

## 配置方法与资源

在 `runs/acceleration-config.json` 中填写当前机器的解释器、服务和资产路径。外部资产目录的 `robouse_rsi/config/experiments/acceleration_8methods.local.json` 可作配置起点。

| 配置 | 内容 |
| --- | --- |
| `output` | 未占用的结果目录 |
| `cases` | 明确的 task、seed、layout |
| `machine` | 解释器、模型服务、资产、端口、模型与推理档位 |
| `machine.benchmark_root` | 含 `env/global_configs.py` 与 `third_party/IsaacLab` 的 RoboDojo 源码根目录 |
| `machine.data_root` | 仿真资产根目录；不要混同模型权重目录 |
| `policy` | `pi05_rlinf` 及 checkpoint、tokenizer、动作排列等设置 |
| `max_steps` | 控制步上限 |
| `case_timeout_seconds / startup_timeout_seconds` | 轨迹与服务启动超时 |

Pi0.5 `59999` 的动作排列配置见 [参考模型指南](native-tool-setup.md)。两个比较组必须保持相同的权重、精度、工具、SAM3 设备、提示、记忆、任务、种子和预算。

此运行器支持八种方法的特定配置，使用范围见 [各方法指南](../robouse_rsi/methods/README.md)。只有实际调用 VLA 的配置才使用共享 Pi0.5；纯 LLM 或代码动作的吞吐变化不意味着外部 LLM 推理被加速。

EMERGE 使用 `emerge_policy_robodojo.yaml` 的验证恢复预设；EmbodiedEVO 使用附着 RoboDojo 的单次 Playground，不自动安排完整冻结与测试。刚体可同场景 reset，布料和流体不支持该快照重置。比较其他工作流时应同时修改两组配置。

## 运行与恢复

```bash
python -m robouse_rsi evaluate acceleration --config runs/acceleration-config.json --acceleration compare --dry-run
python -m robouse_rsi evaluate acceleration --config runs/acceleration-config.json --acceleration compare
```

预览会在所选解释器中检查方法依赖、Isaac 包、FFmpeg 和源码位置，但不启动模型或仿真。预览通过仅表示启动条件通过检查。真正执行前应确保 GPU 容量足够，避免与已有仿真争用资源。

只运行一个条件时，使用 `--acceleration on` 或 `--acceleration off`，并为其指定独立的 `--output`。CLI 覆盖配置；省略时默认 `compare`。YAML 中必须写字符串 `acceleration: "on"` 或 `"off"`，避免被解析为布尔值。两种模式均需安装 Kit。

```bash
python -m robouse_rsi evaluate acceleration --config runs/acceleration-config.json --resume
python -m robouse_rsi evaluate acceleration --report runs/<比较输出目录>
```

恢复要求有效配置、模式和输出目录与原运行一致，保留已完成任务。更换模式或参数应使用新目录。`--report` 读取已记录的模式，不能同时覆盖模式或输出；不同独立运行不会自动配对。

## 阅读报告

同时报告任务成功率、执行状态、实际控制步、模型调用量和墙钟耗时。正常完成且有评分的任务失败仍是有效执行；超时、策略异常、记录缺失或对照未完成不能充当成功的计时样本。

单条件运行保留 `acceleration`、`requested_modes`、`single_mode_run`，不填写配对加速倍数。恢复过的比较保留任务结果，但禁用加速报告，因为中断后的时间不是连续配对测量。模型请求重试不重放机器人动作，重试耗时计入总时间；无法取得的 token 用量保留未知。

若两组实际步数或调用次数不同，应同时解释工作量差异。冷启动、模型加载、策略请求、仿真执行和总时间有记录时应分开报告；不能仅根据一组更早失败就认定系统更快。
