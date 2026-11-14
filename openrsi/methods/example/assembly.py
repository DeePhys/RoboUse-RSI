"""A Python recipe: replace components here, keep execution in the public runtime."""

from openrsi.execution.tools.context import register_context_tools
from openrsi.execution.tools.delegation import register_delegates
from openrsi.orchestration.assembly.agent import (
    attach_code_session,
    bind_workflow,
    build_agent,
    build_context,
    build_memory,
    build_robot,
    register_capabilities,
)
from openrsi.orchestration.assembly.components import AgentComponents


def build(config, services, directory, *, workflow, session=None):
    environment, robot = build_robot(config, services, session=session)
    tools = register_capabilities(config, services, robot, environment)

    # Choose a selector in settings.yaml; memory retains the full interaction record.
    memory, experience, snapshot = build_memory(config, tools, directory)
    register_delegates(config, services, tools, robot)
    context = build_context(config, services, memory)
    register_context_tools(tools, context)

    # Prompt, output contract and visible tools belong to the agent configuration.
    agent = build_agent(config, services, tools)
    agent = attach_code_session(config, agent, tools, robot, environment, directory)
    agent, tools = bind_workflow(config, agent, tools, robot, workflow, services, directory)

    return AgentComponents(
        environment=environment,
        agent=agent,
        tools=tools,
        memory=memory,
        context_builder=context,
        workflow=workflow,
        observe=robot.observe,
        episode_done=robot.done,
        experience=experience,
        experience_snapshot=snapshot,
    )
