# 重构后运行验证（2026-10-31）

验证 OpenRSI 自有 ICL 和监督执行接口。两条正式轨迹均使用 RoboDojo、seed=0、layout=0，
模型为通过已有 Codex 登录调用的 `gpt-6-astra`，推理等级 `xhigh`，每窗口最多执行 10 步。
监督流程的筛查和判定均使用 `xhigh`。

| 模式 | 任务 | 实际控制步 | 结果 |
| --- | --- | ---: | --- |
| GPT 直控 | `align_blocks` | 155 | 16 次决策，score=100，success=true，IK 拒绝 0 次 |
| GPT 监督 Pi0.5 | `general_pickup`，拿起薄荷绿色剪刀 10 cm | 200 | score=0，success=false，正常到达 benchmark 终止条件 |

监督轨迹包含 183 个策略控制步和 17 个修复控制步；发生 15 次在线筛查、8 次专家判定
（含 2 次干预后复核）。两次修复分别在 60→67 步和 107→117 步执行，
77 步和 127 步完成复核。之后 3 次修复建议因预算耗尽被拦截。
这验证了检测、干预、复核与预算限制闭环，不能据此宣称抓取任务成功或复现论文总体指标。

实跑修复了 RoboDojo IK 桥接调用不存在的关节限位方法的问题：由 OpenRSI benchmark
适配层读取真实 articulation 限位，并同步第三方安装补丁和依赖内容校验值。
监督启动文档补充了虚拟环境 `bin` 目录的 PATH 设置，以便找到视频编码工具。
两次早期启动失败均发生在第 0 步，未计入正式轨迹。

提交前复测：`.venv/bin/pytest -q`得到 **298 passed、6 subtests passed**；
有一条第三方 Dash pytest 插件弃用警告。`git diff --check` 与三个依赖包的内容完整性校验通过。

完整本地证据位于 `runs/refactor-smoke/20261031_151314/`：

- `report.json`：配置和结果汇总。
- `direct-retry/`：直控正式轨迹及视频。
- `supervised-retry/`：监督正式轨迹、模型输入输出和视频。

`runs/` 为本地实验目录，不提交 Git。此前案例的说明和演示视频见
[剪刀监督与 ICL 案例](scissors-supervision-and-icl.md)，其视频属于历史案例，并非本次复测轨迹。
