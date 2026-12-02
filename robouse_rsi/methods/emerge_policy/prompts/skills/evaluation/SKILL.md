---
name: evaluation
description: Verify visible effects after execution and choose bounded local recovery.
always: true
---
# Evaluation Skills

Adapted from EMERGE-Policy Emerge/skills/task-verification/SKILL.md at d6d0a2e
(Apache-2.0). RoboUse-RSI invokes the configured verifier role synchronously after
motion or policy feedback. It does not run the upstream delegate_subagent tool.

The verifier only observes and verifies; robot control and recovery remain with
the main Agent. Judge visible conditions that must hold for the current intended
change. Finger contact or apparent enclosure on a support is not a verified lift.
A released placement requires evidence of both placement and release.

Read emerge.verification: passed permits continuation of the subgoal; failed
requires local correction; unknown requires more evidence or a conservative
recovery. Verify again after correction. The benchmark's native scoring, recorded
separately, remains the authority for task success. No imagined outcome is evidence.
