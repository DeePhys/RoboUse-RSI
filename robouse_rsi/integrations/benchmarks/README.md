# 原生 benchmark 适配

本模块把 RoboCasa、RoboDojo、RoboTwin、LIBERO 和 LIBERO-PRO 的原生环境接入 RoboUse-RSI，提供观测、物理控制和原生评测结果。

| 位置 | 职责 |
| --- | --- |
| [config/benchmarks.py](../../config/benchmarks.py) | 每个基准的工厂、codec、依赖路径和可选工具 |
| `loading.py` | 创建原生环境，选择适配器；第三方依赖延迟加载 |
| `robodojo/` | 原生环境工厂、逐步执行接口、材质资源检查和 RoboDojo 专属运动适配 |
| `service.py` | 将 BenchmarkSession 暴露为带操作白名单的服务适配器 |
| `references/robodojo/` | RoboDojo 示范来源读取、校验和输入转换；不选择在线历史 |
| `protocol.py` | `BenchmarkSession` 实现 core 的环境协议，统一生命周期、线程约束与显式原生观测访问 |
| `codecs/` | 适配各环境的 reset、observe、execute、终止条件和 result；输出共同 Observation/ExecutionReceipt/EpisodeResult |
| `observations/` | 原生图像、状态、深度、像素反投影；特权物体信息供评测与记录使用 |
| `control/` | 关节/末端动作转换、IK、伺服、夹爪与底盘控制；不拥有完整恢复计划和策略续跑 |
| `state/` | 捕获与恢复物理状态及原生评测计数，避免恢复物理场景却保留未来评分 |
| `rendering/`、`camera_*.py` | 渲染、标定、黑帧检查及渲染上下文修复 |
| `dependencies.py`、`sim_imports/` | 原生依赖位置、完整性校验和第三方导入兼容 |

## 生命周期

```text
Runtime / Services → BenchmarkSession → 对应 Codec → 原生仿真环境
                       reset / observe / execute / is_done / result / close
```

每个基准通过 `core.ports.EnvironmentCodec` 提供 reset、observe、execute、episode_done、result 和 action_schema。RoboTwin 的 `setup_demo`、RoboCasa 的观测缓存和 RoboDojo 的真实步数读取均在各自 codec 内实现。需要额外原语时，可在基准声明中指定 `tools` 类。该类接收 `(environment, codec)`，按 `BenchmarkTools` 约定声明可用操作和只读操作，实现 `call` 与回合缓存的 `reset`。

普通环境操作和基准扩展工具都在创建 Session 的线程执行。LIBERO-PRO 的相机、运动原语和轨迹读取通过同一会话访问环境。重置回合时清空历史相机缓存，关闭会话后所有操作都会被拒绝。

## 控制能力与方法策略

```text
Orchestration 恢复执行组件
  ├─ Intervention：计划检查、自动修正等既有方法规则
  ├─ Benchmark Control：IK、伺服、夹爪等原生能力
  ├─ Benchmark Observations：图像、状态、反投影
  └─ Benchmark State：物理状态与原生评测状态
```

- `execution/recovery/{robocasa,robodojo,robotwin}.py` 组合控制与方法规则，管理计划执行、预算、策略交回及回退。原生控制通过宿主提供的执行钩子计步、记录反馈，不自行决定实验预算。
- `orchestration/recovery/planning/*_rules.py` 保留既有计划规则，如补充抬升、修正重复失败计划、限制策略交回。这些是恢复方法的行为，不是 benchmark 的固有规则；直接 `load_benchmark` 不加载它们。
- `execution/recovery/robodojo_supervision.py` 是单轨迹监督的执行桥接，修复动作使用真实环境步数和独立的修复上限。
- `state/` 不调用模型或重置策略。Runtime 在恢复物理状态后恢复自身执行账本，并处理策略缓存。

既有恢复流程的预算选项、计划修正规则和 RPC 操作名保持原语义。当前没有统一不同历史实验的计步协议，也不意味着三种仿真器具备相同的控制能力。

## RoboDojo 接入

`robodojo/factory.py` 使用官方环境工厂，构造完成后恢复临时客户端绑定与工作目录。`control/robodojo_execution.py` 在动作进入原生队列前执行 IK 连续性检查，入队成功后更新计数；`observations/robodojo_capture.py` 调用原生观测并按配置检查图像。它们不修改第三方源码或全局环境类。

原生插值、IK 求解、任务物理与评分仍由 RoboDojo 提供。`evaluation/runners/robodojo.py` 为当前环境绑定 RoboUse-RSI rollout，并负责策略异常后的证据保存和中断评分标记。默认失败中止；只有显式配置才对健康的当前状态进行中断评分。使用独立仿真进程，资源根目录必须在任务模块导入前配置。

固定版本的 RoboDojo / IsaacLab 源码保持不变；Python 3.11 / Sim 5.1 环境在启动前检查。Sim 6 暂不支持，不再通过源码补丁兼容。安装和依赖版本见 [环境说明](../../../environment/README.md)。

## 相邻功能归属

| 功能 | 位置 |
| --- | --- |
| RoboTwin → Pi0.5 请求格式 | `integrations/models/robotwin_observation.py` |
| 图像数组布局转换 | `utils/image/arrays.py` |
| WXYZ 四元数计算、控制异常 | `utils/geometry.py`、`core/errors.py` |
| 控制与恢复参数 | `config/control/` |
| 实验数据和结果路径 | `config/paths.py` |
| RoboDojo 进程导入、Kit 参数隔离 | `runtime/hosts/robodojo_imports.py`、`runtime/hosts/kit_args.py` |
| 相机诊断流程与产物 | `runtime/validation/camera.py` |

回归测试使用可控的原生接口替身验证生命周期、预算、计划修正和状态恢复；真实 IK、物理快照及任务效果仍需仿真验证。

## LIBERO-PRO

`load_benchmark("libero_pro", settings={"suite": "libero_object_swap", "task": 2, "seed": 0})` 使用独立 Python 3.11 环境，连接固定版本 RLinf 的 LIBERO-PRO benchmark。`libero.py` 管生命周期；codec 输出统一观测和评分；`control/libero*` 提供 OSC 原语、公共相机和标定反投影。模型图像与标定图像的方向分别处理，原生 `terminated` 才表示成功。

安装、配置和控制协议见 [LIBERO-PRO 指南](../../../docs/libero-pro.md)。

## 标准 LIBERO

`name: libero` 使用 `libero_standard.py`，提供 suite/task/seed、7D OSC、overview/wrist 两视图和原生成功判定，控制步复用统一记录器与 LeRobot 导出。`LIBERO_ROOT` 指定外部安装，模型、资产及依赖不打包。它与既有 `libero_pro` 分开注册。使用方法见 [EMERGE-Policy](../../methods/emerge_policy/README.md) 和 [EmbodiedEVO](../../methods/embodied_evo/README.md)。
