# Learning

Learning 从执行证据生成两类产物：供后续回合使用的经验草稿，以及可以重新定位目标并执行的相对动作计划。工作流决定何时提炼经验，[Context](../context/README.md) 管理知识的存储、发布和读取。

| 入口 | 职责 |
| --- | --- |
| [interfaces.py](interfaces.py) | 定义经验提炼接口 `ExperienceLearner.extract()` 及草稿结构 |
| [assembly.py](assembly.py) | 根据方法配置选择模型提炼器或自定义 Python 工厂 |
| [distillation/](distillation/) | 根据单次尝试的交互证据生成经验草稿，校验草稿格式和证据引用 |
| [plans/](plans/) | 核验已记录回合的终局和动作回执，从分割、深度和动作记录生成相对动作计划 |

## 从交互中提炼经验

HarnessVLA 通过 `components.exploration.learning.summarize_experience` 启用总结。默认提炼器调用配置的模型角色，也可以用 `distiller.factory` 提供实现 `extract(evidence, *, cell, images=(), **options)` 的 Python 对象。两种实现都返回 `drafts` 和 `summary`。探索工作流在写入前统一检查整批 Markdown 草稿的文件名、元数据和当前尝试的证据引用，再由经验库处理发布。配置和运行方式见 [HarnessVLA 指南](../methods/harness_vla/README.md)。

EmbodiedEVO 由执行任务的 Agent 根据反馈生成或修订 Skill 和 Lesson，并通过 `knowledge.write` 写入知识库。知识库负责访问权限、版本和冻结。见 [EmbodiedEVO 指南](../methods/embodied_evo/README.md)。

## 从成功回合导出计划

使用 `robouse-rsi memory freeze --run <回合目录> --task <任务名> --output <计划文件>`。单回合实验可以直接传实验根目录，多回合实验需指定具体回合。导出要求有成功的 benchmark 终局和可用的感知、动作记录。环境成功终止导致最后一个动作块提前结束时，可保留该动作；缺少终局、任务失败或运行取消时拒绝导出。支持的感知工具与计划重放方式见[原生工具指南](../../docs/native-tool-setup.md)。
