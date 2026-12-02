---
name: planning
description: Track the current target, intended change and observable completion criterion.
always: true
---
# Planning

Adapted from EMERGE-Policy Emerge/skills/planning/SKILL.md at d6d0a2e
(Apache-2.0). RoboUse-RSI replaces PLAN.md/update_plan with decision history and
the emerge verification trigger; this limited port has no persisted branch stack.

For a multi-step task, keep a short main line of coarse subgoals in decision notes.
Bind the active target, intended change and observable done criterion before acting.
Do not pre-expand all milestones into fixed robot actions. Work on the current
focus and give delegated policies only that local instruction.

An action reported as completed only means that its execution ended; it does not
automatically complete the current subgoal. Compare current sensor evidence and
the independent verification with the intended change. Motion of the wrong object
is regression. Treat unknown verification as unresolved, then choose a low-risk
observation or local repair. After repeated failure change approach instead of
repeating the same motion. The runtime enforces decision/tool limits, while the
coordinator enforces the configured consecutive recovery limit.
