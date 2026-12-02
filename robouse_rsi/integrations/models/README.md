# 模型适配

`loading.load_model()` 根据 `config/policies.py` 延迟加载原生模型，并检查声明的 benchmark 兼容性。生命周期契约在 `integrations/models/policy.py`，包括 reset、update_obs、get_action 和 close。

Pi0.5、OpenWAM 及 RoboTwin 模型适配放在本目录；`observation.py` 等文件转换输入格式；`service.py`、`http.py` 负责进程或远程策略连接；`servers/` 提供协议服务端。

模型兼容性不代表任意 checkpoint 都能执行该任务。动作表示转换在 `robotics/representations/`，控制算法在 `robotics/motion/`，任务循环与执行预算由 Orchestration 和 Execution 负责。RoboICL 使用模型服务、示范与上下文选择，不是这里加载的原生策略权重。

## 模型注册名

| 注册名 | benchmark | 实现 |
| --- | --- | --- |
| `pi05_libero_rlinf` | LIBERO-PRO | `pi05_libero.py` |
| `pi05_flash` | RoboDojo | `pi05_flash.py` |
| `pi05_openpi` | RoboDojo | `pi05_openpi.py` |
| `pi05_rlinf` | RoboDojo | `pi05_rlinf.py`；指定 `59999` 权重使用 `checkpoint_layout: interleaved` |
| `openwam` | RoboDojo | `openwam.py` |
| `pi05` | RoboCasa | `pi05.py` |
| `robotwin_pi05` | RoboTwin | `robotwin_pi05.py` |

注册名与动作格式以 [config/policies.py](../../config/policies.py) 为准。`icl` 在同一部署目录中标记为 workflow，由 `runtime.launch.policy.load_policy()` 组装，不能传给只接受原生模型的 `load_model()`。

从项目根目录预览配置，不加载模型：

```bash
python -m robouse_rsi serve policy --config "$ROBOUSE_RSI_ASSETS/robouse_rsi/config/models/pi05_robocasa.example.yaml" --dry-run
```

实际运行前修改模型配置中的权重路径与设备，并使用已安装该模型依赖的解释器。参见 [环境安装](../../../environment/README.md)和 [配置启动](../../recipes/launch/README.md)。

参考 RLinf/OpenPI 和 SAM3 分别在隔离进程中加载。固定版本、无代理下载和 JAX checkpoint 转换见 [原生工具会话指南](../../../docs/native-tool-setup.md)。
