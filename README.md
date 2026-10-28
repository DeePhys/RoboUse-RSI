# OpenRSI

OpenRSI 是一个配置驱动的机器人运行框架。运行时根据 benchmark、policy、失败检测器和干预策略等设置组合不同执行逻辑。

## 调用关系

```text
cli.main
  -> runtime.main
    -> openrsi/runtime/run.sh
      -> benchmark 仿真环境与评分
      -> failure_detection 失败检测
      -> intervention 干预执行
      -> agent 模型判断与规划
      -> robot 策略服务与底层 primitive
```

benchmark 仿真进程统一通过 `benchmark.main` 启动，它只转发到 `third_party/RoboDojo` 或 `third_party/RoboTwin` 的官方评测入口。episode 状态机直接遵循官方环境生命周期：RoboDojo 使用 `reset/get_obs/take_action/is_episode_end`，RoboTwin 使用官方 `setup_demo/get_obs/take_action/check_success` 语义；监控所需的格式转换和服务包装位于 benchmark 外的 runtime。

- `cli/`：只解析最顶层方法名并转发参数。
- `benchmark/`：仅负责调用 third_party 官方 benchmark 评测入口。
- `failure_detection/`：统一失败检测输入输出、规则检测、VLM 检测和检测驱动。
- `intervention/`：统一干预输入输出、仿真干预及失败后的恢复分支、回放和快照实现。
- `robot/`：VLA/WAM 客户端、策略服务、协议和底层动作 primitive。
- `agent/`：可用于失败判断或重规划的大模型调用。
- `memory/`：经验库、示例选择和记忆更新。
- `runtime/`：顶层运行编排和进程内 RPC，不实现仿真环境。
- `tools/`：提供给 agent 的受限观测与动作接口。
- `utils/image/`：图像质量检查、深度图和像素定位。
- `utils/io/`：日志与序列化。
- `utils/validation/`：输入和服务状态校验。

## 运行

```bash
cp openrsi/config/env.sh.example openrsi/config/env.sh

python3 -m openrsi.cli.main run pi05 --dry-run
python3 -m openrsi.cli.main policy pi05 --dry-run
python3 -m openrsi.cli.main judge --dry-run
```

实际运行时，`openrsi/runtime/run.sh` 根据 `openrsi/config/env.sh` 和命令参数选择模型、Python 环境、模拟器、检测及干预逻辑。当前提供 `pi05`、`cosmos` 和 `robotwin` 三种 policy family，后续实现可通过相同配置边界接入。

## 组合式运行配置

顶层配置将 ICL、memory、监控和干预作为独立策略组合。仅运行 ICL 和 memory：

```bash
python3 -m openrsi.cli.main run \
  --config openrsi/config/profiles/icl_only.json \
  --dry-run
```

启用主动监控和干预：

```bash
python3 -m openrsi.cli.main run \
  --config openrsi/config/profiles/icl_monitored.json \
  --dry-run
```

`monitor.mode` 支持 `off`、`passive` 和 `active`。只有 `active` 会触发 intervention；`passive` 只把检测结果记录进 interaction，`off` 完全跳过监控。统一 episode 状态机位于 `openrsi/runtime/episode.py`。它直接调用官方环境对象，OpenRSI 的 `Observation`、`ActionChunk` 和 `ExecutionReceipt` 只存在于 benchmark 外部的 agent/runtime 层。

## Submodule

普通 `git clone` 不会下载第三方项目。按需初始化：

```bash
git submodule update --init third_party/RPent
```

初始化当前登记的全部依赖：

```bash
git submodule update --init
```
