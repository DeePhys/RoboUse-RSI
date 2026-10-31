"""Model-visible capabilities; orchestration and privileged scoring are excluded."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ToolSpec:
    name: str
    operation: str
    capability: str


TOOLS = (
    ToolSpec("meta", "env_meta", "observation"),
    ToolSpec("state", "read_state", "observation"),
    ToolSpec("render", "render", "observation"),
    ToolSpec("unproject", "unproject", "observation"),
    ToolSpec("move_to", "move_to", "motion"),
    ToolSpec("nudge", "nudge", "motion"),
    ToolSpec("lift", "lift", "motion"),
    ToolSpec("rotate", "rotate", "motion"),
    ToolSpec("gripper", "gripper", "motion"),
    ToolSpec("execute_plan", "execute_plan", "motion"),
    ToolSpec("reset_window", "reset_window", "recovery"),
    ToolSpec("resume_policy", "call_cosmos", "policy"),
)
BY_OPERATION = {tool.operation: tool for tool in TOOLS}
