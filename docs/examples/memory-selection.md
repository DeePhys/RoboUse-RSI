# 示例：anchor 如何选择机器人交互记忆

RoboICL 的 anchor 选择器保留包含指定控制步的完整交互，并用 GAP 标注省略区间。本例说明送入模型的历史如何变化；原始存储始终完整，不是删除机器人数据。

## 一个具体例子

设任务上限为 200 步，历史容量为 8，保留最新交互。采样点按 `i * maximum // capacity` 计算，其中一个名额留给最新交互：`0、25、50、75、100、125、150`。

假设每次调用实际执行 10 步：

| 历史片段 | 第 20 步决策时 | 第 30 步决策时 |
| --- | --- | --- |
| 0–10 | 命中 anchor 0，保留 | 命中 anchor 0，保留 |
| 10–20 | 最新片段，保留 | 不命中 anchor，不再最新，替换为 GAP |
| 20–30 | 尚未发生 | 命中 anchor 25，同时为最新片段，保留一次 |

anchor 25 选中整个 20–30 片段，不要求新增第 25 步的观测。一般选择条件为 `start < anchor <= end`，anchor 0 特别保留首段。它按实际控制步选择，不按消息数选择，也不是等容量用满才裁剪。

## 模型接收到的顺序

```text
第 20 步：
任务 / 固定示范 → 观测 0 → 动作 0–10 → 实际回执
→ 观测 10 → 动作 10–20 → 实际回执 → 当前观测 20

第 30 步：
任务 / 固定示范 → 观测 0 → 动作 0–10 → 实际回执
→ 观测 10 → GAP [10,20)
→ 观测 20 → 动作 20–30 → 实际回执 → 当前观测 30
```

GAP 保留被省略区间的执行步数、预测/丢弃步数、动作意图和中断摘要，省去完整动作数组和中间交互。边界观测保持可见；意图不代表目标已经完成，不能从 GAP 推断场景连续或任务成功。

以上数字用于解释算法。真实动作可能被控制器截断，选择器使用回执中的实际区间，不能用“模型轮次 × 请求动作数”替代。

## 修改和查看

```bash
python -m openrsi methods run --config openrsi/methods/examples/context_anchors.yaml --dry-run
```

这个可运行配置使用六个历史名额与 1-shot 示范。修改 `components.history.memory.count` 时同步设置 `components.policy.execution.memory_capacity`；动作长度须与专家轨迹的协议匹配。运行资源见 [RoboICL](../../openrsi/methods/robo_icl/README.md)。

运行后打开 `python -m openrsi ui runs`：在 Runtime 检查记忆选择，在 LLM 详情核对实际保留的消息、GAP 和图片。完整输入位于该 episode 的 `llm/`，原始动作与反馈位于 Benchmark/Runtime 记录。仅检查配置不能证明模型使用了指定上下文，应检查提交的请求。

[Memory](../../openrsi/memory/README.md) · [记录格式](../../openrsi/runtime/RECORDING.md)
