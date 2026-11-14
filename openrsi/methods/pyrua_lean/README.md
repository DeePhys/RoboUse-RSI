# PyRUA-Lean

方法 ID：`pyrua_lean`。配置入口：[settings.yaml](settings.yaml)；部署配置：[runtime.yaml](runtime.yaml)。

模型逐轮提交 Python cell，在持久会话中读取观测、调用原语并完成局部重试。`settings.yaml` 配置代码模型和运行预算，`execution/code/native/pyrualean.py` 将该方案接入共享 NativeCodeContext。

## 本方法的设置

实验参数集中在 [settings.yaml](settings.yaml)，服务连接和资源路径位于 [runtime.yaml](runtime.yaml)。`method.yaml` 只保存名称和简介。设置位于 `components.<名称>`，`roles` 绑定五类功能职责；公共接口通过 `defaults` 加载。完整结构见 [配置指南](../README.md)。

本方法的组件：`loop`、`coder`、`code_policy`。共享职责不会额外发起调用。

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
python -m openrsi methods run pyrua_lean --dry-run
python -m openrsi methods run pyrua_lean
```

解释器路径相对本设置文件解析。SAM3 和仿真资源需自行准备；dry-run 不调用模型。检查 cell 间变量保留、请求图像与输出回传、异常后的有效动作记录。

创建自己的方法见 [示例](../example/README.md)；整体扩展边界见 [方法指南](../README.md)。

## 提示词和记忆

具体入口、可配置字段和输出格式见 [八种方法的代码核对](../../../docs/method-context-design.md)。这些入口按实际运行协议区分；不支持的组合不会自动降级。

## 提示词修改入口

`settings.yaml → components.coder.execution.prompt_file` 指向 `prompts/controller.md`。模板中的 `{{execution}}`、`{{api}}`、`{{knowledge}}`、`{{task}}` 分别由公共执行器、实际机器人接口、机器人知识和当前任务提供。可以在各段之间增加方法指导文字；无需复制 API 签名。`instructions_file` 可另加实验指令，默认没有额外指令。
