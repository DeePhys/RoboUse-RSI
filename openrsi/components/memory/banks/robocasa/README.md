# RoboCasa 恢复经验库

这里存放可检索的恢复经验和任务配置，不是运行中的轨迹记忆，也不是统一的可执行 Skill 库。条目包含导入的历史经验和先验；其中的来源、置信度和实验结论应按各文件的 evidence 理解，不代表当前 OpenRSI 已重新验证。

## 目录与接口

| 位置 | 内容 |
| --- | --- |
| `global/<id>.md` | 可跨任务检索的经验正文和元数据 |
| `task_only/<task>.json` | 既有流程的任务参数记录，不等于任务级文本经验 |
| `MEMORY.md` | 从条目重建的索引 |
| `inbox/<cell_tag>/` | 新经验与参数草稿，运行流程只写这里 |
| `_internal/conflicts/` | 与已发布内容冲突的草稿 |
| `_internal/merged/` | 已处理的 inbox 归档 |

通用经验输入另外支持 `tasks/<task-key>/*.md` 和 `task_classes/<class-key>/*.md`。这些文档需要匹配的 scope/scope_key；当前 inbox 发布器只处理 global 经验和 task_only 参数，不自动进行跨层晋升。

| 实现 | 位置（相对 `components/memory/`） |
| --- | --- |
| 元数据、正文、任务参数校验 | `definition/schema.py` |
| 校验、索引重建、显式发布与冲突归档 | `management/store.py` 的 MemoryBank |
| 经验导入与检索 | `memory_in/experience.py`、`memory_out/experience.py` |
| 渲染模型输入 | `components/context/experience.py`（相对 `openrsi/`） |

实现由 RPent 代码改编，来源与许可证见项目 [许可证说明](../../../../../licenses/Spotter-NOTICE.txt)和相关源码头部。当前接口位于 OpenRSI，不运行旧 `recovery_explore` 或 `cli/memory_cli.py`。

## 查询与维护

在项目根目录查询经验：

```bash
python -m openrsi memory select --instruction "pick up the object" --situation "closed empty"
```

默认经验库为本目录，可通过 `MEMORY_BANK=/path/to/bank` 选择另一个目录。查询结果由调用方加入 context，不自动进入所有 Agent。

校验与维护使用 Python API；当前 `openrsi memory` 没有 validate、build-index 或 merge-inbox 子命令：

```python
from openrsi.components.memory.management.store import MemoryBank

bank = MemoryBank("openrsi/components/memory/banks/robocasa")
problems = bank.validate()
print(problems)

# 显式维护示例，检查草稿后按需调用：
# preview = bank.merge_inbox("PnPCounterToSink_s3", dry_run=True)
# result = bank.merge_inbox("PnPCounterToSink_s3")
# index_path = bank.rebuild_index()
```

`dry_run=True` 不发布条目或归档草稿，但仍会创建必要目录和锁文件。`rebuild_index()` 重写 MEMORY.md；它不是完整校验的替代，无法解析的条目会进入待修复列表。运行流程不自动发布经验，也不直接改写已发布正文。

## 新经验格式

草稿放在 `inbox/<cell_tag>/new_global_<kind>_<slug>.md`。例如：

```text
inbox/PnPCounterToSink_s3/new_global_strategy_check-object-after-lift.md
```

下面只是格式示意，实际 evidence 必须来自真实记录：

```yaml
---
id: check-object-after-lift
scope: global
kind: strategy
title: Check that the object follows the gripper after lifting
applies_when: verifying a grasp after closure and lift
symptom: [closed empty, object did not move]
evidence:
  cells: [PnPCounterToSink_s3]
  attempts: 1
confidence: single-shot
related: []
---
```

正文要求结论和以下三个小节，标题必须保持原样；Related 可选：

```text
Check whether the object rises with the gripper before continuing transport.

**Why:**
A closed gripper alone does not establish that the object is held.

**How to apply:**
Compare the object and gripper in the images before and after lifting.

**Falsify:**
Occlusion or camera movement makes the comparison inconclusive.

**Related:**
```

`kind` 可为 primitive、perception、strategy、failure 或 infra。id 使用不带前缀的 kebab-case 名称，发布后与文件名一致；symptom 非空，related 是已有条目的裸 id 列表。

可执行条件应使用模型可获得的观测证据；不要把 object_xyz、is_grasped、task_success 等特权真值写成在线模型的操作依据。仅适用于单一任务的知识不要冒充通用规律。

## 发布、去重与冲突

先查看索引，再比较相关条目的正文。`merge_inbox(cell_tag)` 在文件锁内处理一个草稿目录：

| 情况 | 结果 |
| --- | --- |
| 新 id | 发布到 global |
| 相同 id、相同正文 | 合并 evidence.cells，累加 attempts，重新计算置信度 |
| 相同 id、不同正文 | 归档冲突，保留已发布正文 |
| 任务参数已存在且内容不同 | 归档 JSON 冲突，不覆盖原配置 |
| 草稿不合法或被跳过 | 报告原因，保留 inbox 供修正 |

经验置信度是证据累积等级：至少 3 个 cell 且来自至少 2 个任务为 verified；至少 2 个 cell 为 probable；否则为 single-shot。cell_tag 的任务识别依赖 `_s<seed>` 约定。等级不等同于当前任务的成功概率，重复提交同一证据也不应被当作新的独立实验。

全部处理完成且没有 skipped 项时，inbox 移入 merged 并重建索引。冲突需单独审阅，不由合并器自动裁决。任务 JSON 的完整字段与数值约束见 `definition/schema.py` 的 TASK_FIELDS 和 validate_task_record。

返回 [Memory 指南](../../README.md)。
