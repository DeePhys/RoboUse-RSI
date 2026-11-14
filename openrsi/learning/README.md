# Learning：从证据生成可复用内容

Learning 接收执行证据，输出知识草稿或可复用计划。Orchestration 决定何时提炼；Memory 管理草稿发布、知识版本和冻结。调用历史记忆或保存原始回执不算一次学习更新。

| 入口 | 功能 |
| --- | --- |
| `interfaces.ExperienceLearner` | `extract(evidence, *, cell, images=(), **options)` 返回 drafts 和 summary |
| `assembly.build_learner` | 选择模型提炼器或程序工厂 |
| `distillation.experience.ExperienceDistiller` | 根据实际证据调用模型，生成带引用的 Markdown 草稿 |
| `validation.validate_drafts` | 检查结构、文件名、知识协议、当前证据引用和置信度 |
| `distillation.grounded_plan.generate_plan` | 将符合要求的感知与执行轨迹转换成相对动作计划 |
| `distillation.frozen_plan.freeze_plan` | 读取运行记录，检查动作回执及终止结果后保存计划 |

程序学习器使用 `factory(services=..., **settings)`，提供 `extract` 接口。模型学习器通过角色绑定注入生成服务。二者的结果在探索运行器中经过相同校验，全部验证后才写入草稿区；代码学习器不会获得绕过发布或冻结规则的权限。

HarnessVLA 的 `components.exploration.learning.distiller` 可以选择 `{role: distiller}` 或 `{factory: ..., settings: ...}`。它与 `learning.factory` 不同：后者是构造探索/测试 campaign 的配置钩子。探索和总结默认关闭，启用示例见 [learning_exploration.yaml](../methods/examples/learning_exploration.yaml)。

当前 Learning 不提供优化器或模型参数训练后端。grounded plan 的程序生成和模型经验提炼都是实际实现，知识效果需要另外验证，不能把结构校验当作效果验证。

## 主 Agent 内完成学习

Learning 的功能还可以由正在执行任务的 Agent 承担：读取交互经历，生成或修订 Skill/Lesson，再调用 knowledge.write。这条路径使用 memory/knowledge 的权限、版本和冻结机制，不强制调用独立 ExperienceLearner，也不经过其特定的草稿 frontmatter 校验。knowledge.write 本身仅保存内容；生成与修订内容的决策才是 Learning。

例如 EmbodiedEVO 使用这条路径。主 Agent 同时维护上下文和知识的示例见 [context_agent_managed.yaml](../methods/examples/context_agent_managed.yaml)。程序和模型都可以调用相同操作，不要求五个功能各自拥有独立 Agent。

## 配置与运行

从项目根目录预览探索与提炼配置：

```bash
python -m openrsi methods run --config openrsi/methods/examples/learning_exploration.yaml --dry-run
```

实际运行需要模型、环境和可写知识目录。准备阶段产生的草稿、发布知识和测试结果应分开保存；如何启用探索、冻结并复用知识，见 [HarnessVLA](../methods/harness_vla/README.md)。
