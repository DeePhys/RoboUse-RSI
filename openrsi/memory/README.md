# Memory：定义、输入、输出、管理

memory 保存和选择有来源的证据，通过协议转换外部格式。它不调用模型服务、运行实验、决定干预动作或拼装完整提示。

```text
运行期：Interaction / ToolResult / 工具调用消息
      → 输入协议 → memory_in 校验 → MemoryStore（MemoryUnit）
      → full / anchor 选择 → ContextView → 输出协议 → context

经验与示例：文件 → memory_in → MemoryEntry
      → 作用域过滤 / 排序 / 去重 / 数量预算 → 检索结果 → context

离线制作：cli → runtime/datasets → services / 数据适配器
                              → 待审核示例和标注
```

## 职责

| 位置 | 职责 |
| --- | --- |
| `definition/unit.py`、`protocol.py` | 稳定执行单元、事件、快照引用、执行元数据、输入输出协议。 |
| `definition/query.py` | 经验查询的作用域、查询参数、候选与结果；MemoryEntry 是检索载体，不是第二套执行历史存储。 |
| `definition/schema.py` | 经验文档格式及校验；沿用已发布文档的 frontmatter。 |
| `memory_in/` | 输入转换与校验；读取经验、已批准示例；校验模型标注。 |
| `management/units.py` | MemoryUnit 与观测资源存储、提交顺序、深拷贝隔离及重置。 |
| `management/store.py` | MemoryBank 文档校验、全局经验发布、证据合并、冲突保留和索引。 |
| `memory_out/` | 轨迹视图、经验和示例的纯检索；输出编码不负责完整提示渲染。 |
| `protocols/` | Interaction、工具消息、工具能力的转换；`robodojo/` 明确承载参考数据格式、来源与动作一致性检查。 |
| `episode.py`、`trajectory.py`、`tool_memory.py` | 不同调用方的组合入口，共用 MemoryUnit 和 MemoryStore。 |

## 运行期单元和观测顺序

`MemoryUnit` 包含身份、前后观测引用、有 schema 的事件、执行信息和来源。
事件包括 proposal、feedback、annotation；检测和干预分别使用
`openrsi.monitor_event/v1` 与 `openrsi.intervention_event/v1`。

同一步可以有多个不同观测：例如拒绝动作或重规划反馈并未推进仿真时钟。
输出视图使用每条单元的**带 key 的快照引用**，不按步数取最新值覆盖历史。
只有内容相同的重复观测才省略；变化后的观测必须出现在相应反馈之后。

`StructuredContextProtocol` 输出动作、回执、检测事件和干预事件。
旧档案中保存在 provenance.attributes 的事件仍可读出。
`records()` 恢复框架交互用于监控；`context_items()` 给出含 GAP 和事件的完整选中视图。
anchor 模式下 `context()` 同样保留被选中单元之前的零步事件及当前反馈尾部。

```python
from openrsi.memory.episode import InteractionMemory, AnchoredInteractionMemory
from openrsi.memory.tool_memory import ToolMemory

full = InteractionMemory()
anchored = AnchoredInteractionMemory(25, maximum=200)
tools = ToolMemory()  # 可分别注入 input_protocol 与 output_protocol
```

full 不采样；anchor 只改变输出视图，底层保存全部记录。固定锚点计算保持
`i * maximum // count`，最新片段可占一个名额。GAP 表示省略内容，不能据此推断连续执行或任务成功。

工具消息捕获的零步尝试暂存于请求 tail；原生 Interaction 和 ToolResult 会直接保存零步单元。
存储是进程内的；reset 开始新 episode，不具备进程重启后的自动恢复。

## 经验作用域与检索

`MemoryScope` 支持 episode、task、task_class、global。非 global 必须给出准确的 key；
查询只纳入显式列出的作用域，不按相近名称跨任务读取。当前文件导入支持：

```text
<bank>/global/<id>.md
<bank>/tasks/<task-key>/<id>.md
<bank>/task_classes/<class-key>/<id>.md
```

任务和任务类文档必须在 frontmatter 声明对应 `scope` 和 `scope_key`。
`task_only/*.json` 仍是原有实验配置记录，不冒充任务级经验文档。
已发布全局经验不自动提升、归类或改写；旧 `merge_inbox()` 只发布全局经验。

```python
from openrsi.memory.definition.query import MemoryQuery, MemoryScope
from openrsi.memory.memory_in.experience import load_experiences
from openrsi.memory.memory_out.experience import retrieve

entries = load_experiences("openrsi/memory/banks/robocasa")
query = MemoryQuery(
    instruction="pick up a mug", situation="grasp missed", limit=3,
    scopes=(MemoryScope(), MemoryScope("task", "CoffeeSetupMug")),
)
result = retrieve(entries, query)
# result.matches: entry + score + reason；由 context/experience.py 渲染。
```

任务匹配、原语匹配和情境匹配共用一个总数量预算；同作用域同 ID 去重。
当前检索是词项匹配，不是向量检索。任务、任务类和全局查询已具备明确接口，
但轨迹自动提炼、经验自动晋升与持续学习闭环尚未实现。

## 离线工具及调用入口

- `runtime/datasets/fewshot.py`：从实验记录制作示例，context/examples.py 负责正文排版。
- `runtime/datasets/annotation.py`：注入 annotator 服务；context/annotation.py 组织提示；memory_in/annotations.py 校验结果。新标注一律 `approved=false`。
- `runtime/recovery/attempts.py`：读取历史尝试日志；context/attempts.py 渲染失败记录。
- `services/message_retention.py`：供应商消息裁剪的唯一实现，Qwen 已接入。
- `config/defaults/memory.json`：检索词表、任务分组和标注提示/参数；数据根目录在调用边界通过 config/memory.py 解析环境设置。

现有 CLI 命令保留，新 Python 调用方应使用当前模块路径，不保留已移除入口的转发层：

```bash
python -m openrsi.cli.main memory select --instruction 'pick up a mug' --kind pnp --limit 3
python -m openrsi.cli.main memory select --task CoffeeSetupMug --task-class grasp --instruction 'pick up a mug'
python -m openrsi.cli.main memory build --help
python -m openrsi.cli.main memory annotate --help
python -m openrsi.cli.main memory fewshot --help
python -m openrsi.cli.main memory reference --help
```

`MEMORY_BANK`、`FEWSHOT_BANK` 继续支持覆盖数据目录。经验库及示例不会自动加入所有 agent，
调用方应显式检索并将结果交给 context。已有监督 CLI 保持这条调用链。
