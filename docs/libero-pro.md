# 使用 LIBERO-PRO

本指南将 LIBERO-PRO 接入 RoboUse-RSI 的 Agent、运动原语和 Pi0.5 策略。适用于 Linux/NVIDIA 环境；需要仿真资产、模型权重以及配置中选择的模型服务。以下命令从项目根目录执行。

## 准备依赖与资产

LIBERO-PRO 使用独立的 Python 3.11、MuJoCo 3.3.0 和 robosuite 1.5.2 环境。源码位置与固定提交见 [LIBERO 源码清单](../environment/sources/libero-reference-sources.json) 和 [模型源码清单](../environment/sources/model-sources.json)。先按清单检出源码，再安装包含本地路径的依赖。

```bash
uv venv --python 3.11 .venvs/libero-pro
uv venv --python 3.11 .venvs/libero-policy
uv venv --python 3.11 .venvs/planner
uv pip install --python .venvs/libero-pro/bin/python --no-deps -r environment/benchmarks/libero-pro-resolved.txt
uv pip install --python .venvs/libero-policy/bin/python --no-deps -r environment/policies/libero-policy-resolved.txt
uv pip install --python .venvs/planner/bin/python -r environment/controller/native-planner-requirements.in
python -m robouse_rsi assets download --manifest robouse_rsi/assets/manifests/libero_pi05.json --destination . --receipt runs/libero-policy-assets.json
python -m robouse_rsi assets download --manifest robouse_rsi/assets/manifests/libero_perception_tokenizer.json --destination . --receipt runs/libero-perception-assets.json
```

下载器默认不读取环境代理，已有且校验一致的文件会复用。LIBERO-PRO 的场景资产来自对应源码版本。模型配置选择 Codex 原生会话时，还需要在运行用户下完成登录；服务接口见 [原生工具会话](native-tool-setup.md)。

## 配置并运行

复制 [实验配置](../robouse_rsi/recipes/experiments/native_tool_libero.yaml)，按机器修改服务解释器、权重路径、任务、seed 和预算。默认使用本地经验目录 `data/memory/libero-local`；它不自动载入公开经验库。

```bash
python -m robouse_rsi agent --config robouse_rsi/recipes/experiments/native_tool_libero.yaml --output runs/libero-pro-example --dry-run
MUJOCO_GL=egl PYOPENGL_PLATFORM=egl .venvs/libero-pro/bin/python -m robouse_rsi agent --config robouse_rsi/recipes/experiments/native_tool_libero.yaml --output runs/libero-pro-example
```

预览只检查配置。实际运行时由仿真环境管理控制，Pi0.5 和 SAM3 在独立服务进程内运行。每次实验使用新的输出目录。需要方法级探索与冻结时，从 [HarnessVLA](../robouse_rsi/methods/harness_vla/README.md) 的设置开始。

如需使用公开参考经验，显式下载并修改 `experience.root`：

```bash
python -m robouse_rsi assets download --manifest robouse_rsi/assets/manifests/libero_reference_memory.json --destination . --receipt runs/libero-memory-assets.json
```

有经验与无经验运行应分别记录来源。参考库中出现过的任务或 seed 不能作为未见任务的证据；只读评测前后应核对知识快照。

## 控制与结果

LIBERO-PRO 适配器提供图像、状态、标定反投影与 OSC 原语。模型图像和标定图像有各自的方向约定，不能直接把显示像素当作另一视图中的像素。输入转换由适配器负责。

任务成功以原生环境判定为准；Agent 的 `finish` 或正常退出不等于成功。环境终止时会立即停止动作，即使模型没有再写总结。查看 `benchmark-result.json`、运行结果、工具回执和图像，并通过 [实验界面](../robouse_rsi/ui/README.md) 检查过程。

| 实现 | 入口 |
| --- | --- |
| 生命周期与任务选择 | [libero.py](../robouse_rsi/integrations/benchmarks/libero.py) |
| 公共环境协议 | [Benchmark 指南](../robouse_rsi/integrations/benchmarks/README.md) |
| 模型和原语服务 | [服务指南](../robouse_rsi/runtime/services/README.md) |
| 经验选择与冻结 | [Memory](../robouse_rsi/memory/README.md) |

`libero_pro` 与标准 `libero` 分开注册。它们的依赖、任务集和策略权重不能仅通过改名互换；标准 LIBERO 方法入口见 [EMERGE-Policy](../robouse_rsi/methods/emerge_policy/README.md) 和 [EmbodiedEVO](../robouse_rsi/methods/embodied_evo/README.md)。
