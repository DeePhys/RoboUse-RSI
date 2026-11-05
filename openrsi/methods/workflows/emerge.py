"""EMERGE uses the existing runtime-owned decision/execute/feedback contract."""

from openrsi.methods.workflows.agent import AgentWorkflow


class EmergeWorkflow(AgentWorkflow):
    """The injected EmergeAgent coordinates skills, verification and recovery."""
