"""Assemble the reference RoboCasa controller using the shared RoboUse-RSI agent loop."""

from pathlib import Path
from types import SimpleNamespace

from robouse_rsi.orchestration.agents.native_tools import NativeToolAgent
from robouse_rsi.orchestration.agents.runner import AgentRunner

REFERENCE_RULES = {
    "episode_boundary": "You drive until state.success == true or the command budget runs out.",
    "stop_rule": "- Stop when state.success == True. Call finish(status='success', ...).\n"
    "- If genuinely stuck after honest exploration, call finish(status='stuck', ...).",
    "finish_tool": "- finish(status, summary): Signal task completion.",
    "policy_window": "Omit max_chunks. Ordinary RoboCasa defaults to 70; Target50 exports\n"
    "   maximum chunk count=40 to lock its protocol. Do NOT pass settle_patience\n"
    "   (default 999 disables settle detection).",
    "finish_workflow": "6. FINISH: When state.success == true, call finish(status='success').\n"
    "7. If stuck, call finish(status='stuck', summary='...').",
    "audit_rule": "- Save artifacts BEFORE calling finish. Stop immediately after writing the audit; "
    "do not chat further.",
}

ACTION_LIMIT_RULES = {
    "episode_boundary": "You drive until the environment reports success or the remaining control "
    "steps are used.",
    "stop_rule": "- The environment ends the episode automatically. If stuck, inspect the "
    "observations and try another grounded action.",
    "finish_tool": "",
    "policy_window": "Each delegation executes up to {chunks} OpenWAM chunks of {window} steps each. After each chunk, check grasp contact and use fresh observations for the next prediction. The planner regains control after the delegation, "
    "clipped at environment termination.",
    "finish_workflow": "6. Reassess after each action window and continue until the environment "
    "terminates.",
    "audit_rule": "- Write the audit as needed while the environment is active.",
}


def build_runner(session, tools, ep, *, max_decisions=100):
    world = tools.world
    registry = tools.registry()
    bounded_by_actions = world.action_limit is not None
    rules = dict(ACTION_LIMIT_RULES if bounded_by_actions else REFERENCE_RULES)
    if bounded_by_actions:
        rules["policy_window"] = rules["policy_window"].format(
            window=tools.policy_window, chunks=tools.policy_max_chunks
        )
    prompt = (
        (Path(__file__).resolve().parents[1] / "prompts/robocasa_target50.md")
        .read_text()
        .format(memory_files="\n".join(tools.memory), **rules)
    )
    prompt += f"\nTask: {world.sim.task_name} / {world.sim.split}. Seed: {world.sim.seed}. Audit filename: {tools.audit_name}."
    schema = {
        "type": "object",
        "properties": {
            "status": {"type": "string", "enum": ["success", "failure", "stuck"]},
            "summary": {"type": "string"},
        },
        "required": ["status", "summary"],
        "additionalProperties": False,
    }
    agent = NativeToolAgent(
        session,
        SimpleNamespace(
            instructions=prompt,
            allowed_tools=[s.name for s in registry.specifications()],
            allow_finish=not bounded_by_actions,
            result_schema=schema,
        ),
    )
    return AgentRunner(
        agent=agent,
        tools=registry,
        observe=world.observe,
        episode_done=lambda: world.terminal or tools.infra is not None,
        max_decisions=max_decisions,
        max_tool_calls=None if bounded_by_actions else 100,
        recorder=ep,
    )
