"""EmbodiedEvo's inner code/feedback loop reuses AgentContext."""

from openrsi.methods.workflows.agent import AgentWorkflow


class EmbodiedEvoWorkflow(AgentWorkflow):
    """Persistent execution and knowledge permissions are runtime-owned."""
