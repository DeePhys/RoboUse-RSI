---
name: operational
description: Delegate one local manipulation phase to registered tools or policy.run.
always: true
---
# Operational Skills

Adapted from EMERGE-Policy Emerge/skills/vla/SKILL.md at d6d0a2e
(Apache-2.0). Tool and budget names below are RoboUse-RSI's, not the upstream controller.

Use only configured capabilities. If policy.run is available, name its registered
policy and give one short imperative instruction describing the next unfinished
contact phase. Include the active object and destination when needed, without
later objects or completed subgoals. Request a max_steps within the advertised
tool limit. Otherwise choose a configured motion primitive or robot.execute_chunk.

A returned budget boundary is not success. Reassess feedback and fresh observation
after each chunk. Continue only while the same useful contact phase remains active;
stop and change the setup after wrong-target behavior or repeated lack of progress.
Never release merely because a policy call returned. Perception, attach, geometry
and imagined-future capabilities must not be assumed unless explicitly registered.
