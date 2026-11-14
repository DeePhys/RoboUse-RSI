# HarnessVLA / RPent

方法 ID：`harness_vla`。配置入口：[settings.yaml](settings.yaml)；部署配置：[runtime.yaml](runtime.yaml)。

Agent 调用冻结 VLA 和解析运动原语，并读取任务经验。默认直接执行；探索、总结由配置开关选择。

## 配置组织

[settings.yaml](settings.yaml) 集中展示实验设置。公共接口通过 `defaults` 导入，方法不再重复填写原语的参数 Schema。

| 想修改什么 | 修改位置 |
| --- | --- |
| 环境、任务、模型名称 | `environment`、`model` |
| 控制 Agent 的指导 | `prompts/controller.md`，由 `components.controller.agent.instructions_file` 选择 |
| Agent 类型、可见工具、单轮调用数 | `components.controller.agent` |
| 解析原语接口 | `defaults` 引用的公共 `config/presets/tools/libero.yaml`；自定义接口可引用自己的预设 |
| VLA 输入适配、感知配置 | `components.vla.execution.policies`、`components.executor.execution.perception` |
| VLA Skill 时长、停止条件 | `components.executor.execution.skills` |
| 历史选择、经验目录和访问模式 | `components.history.memory`、`components.history.memory.experience` |
| 步数、决策和工具调用预算 | `components.executor.execution` |
| 是否探索、是否总结、探索次数 | `components.exploration.learning` |
| 权重、设备、服务连接与角色绑定 | `runtime.yaml` |

目录只保留 settings、runtime、method 三份 YAML。`method.yaml` 是展示信息，不参与运行。

## 加载与运行

加载器先处理模板继承，以 `runtime.yaml` 为运行基础，再合并工具、Skill 和执行设置。`components.controller.agent` 补充或覆盖 Agent 配置，记忆选择器和经验库分别传给对应模块，最后调用学习配置函数选择实验阶段。修改这些内容不需要复制执行循环。

```bash
python -m openrsi methods run harness_vla --dry-run
python -m openrsi methods create my_harness --from harness_vla
python -m openrsi methods run my_harness --dry-run
python -m openrsi methods run my_harness
```

`--dry-run` 校验并显示最终合并配置，不启动模型或仿真。复制方法时，提示词路径和本地扩展工厂会指向新目录。对象递归合并、数组整体替换；详细优先级和扩展接口见 [方法指南](../README.md)。

## 探索与总结

`components.exploration.learning` 中的 `explore_before_execute`、`summarize_experience` 默认均为 false。`campaign.py:prepare` 将所选阶段转换成公共 campaign；实际执行、经验提炼、发布、冻结和新会话读取由库实现。

- 两项关闭：直接执行。
- 开启探索：尝试任务，发布并冻结经验，再用新会话只读执行。
- 仅开启总结：执行并提炼经验，没有额外测试阶段。

总结产物是经验文本，不自动变成可执行 Skill；关闭总结不会调用提炼模型。默认配置中的同任务重跑不等于未见任务迁移，后者需要显式区分探索和测试任务。VLA、感知模型与经验语料也须与所选任务匹配。
