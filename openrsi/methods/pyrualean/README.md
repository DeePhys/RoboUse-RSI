# PyRUA-Lean

模型逐轮提交 Python cell，在持久会话中读取观测、调用原语并完成局部重试。`settings.json` 配置代码模型和运行预算，`execution/code/native/pyrualean.py` 将该方案接入共享 NativeCodeContext。

## 本方法的设置

直接编辑 [settings.json](settings.json)。`method.json` 仅描述已有入口，用于 `openrsi methods list/show`，不启动服务。这里的设置是可编辑的方法起点；`config/` 中已有实验预设继续保留各自的实验条件。

| 字段 | 作用 |
| --- | --- |
| `method` | 外层 native_policy 工作流 |
| `max_turns` / `max_wall_seconds` | 模型轮次和总时间预算 |
| `policy_python` / `sam3_checkpoint` | 代码进程解释器和感知资源 |
| `services` / `bindings` / `policy` | 可选 VLA 服务及调用限制 |
| `model_transport` / `base_url` / `api_key_env` | 模型服务；密钥由环境变量提供 |

## 实现与扩展

进程协作在 `execution/code/native`，next-cell 交互在 `execution/code/dialogue`，持久执行与原语在 `execution/code/kernel` 和 `primitives`。修改 cell 提交流程应替换对应工作流；修改机器人能力进入 Robotics，不能绕过主线程动作执行。

## 使用

```bash
python -m openrsi pyrualean --config openrsi/methods/pyrualean/settings.json --task general_pickup --dry-run
```

解释器路径相对本设置文件解析。SAM3 和仿真资源需自行准备；dry-run 不调用模型。检查 cell 间变量保留、请求图像与输出回传、异常后的有效动作记录。

创建自己的方法见 [示例](../example/README.md)；整体扩展边界见 [方法指南](../README.md)。
