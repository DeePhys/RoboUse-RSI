"""Compatibility entry for older EMERGE deployments; recipes use AgentWorkflow."""

from pathlib import Path

from robouse_rsi.orchestration.workflows.agent import AgentWorkflow
from robouse_rsi.orchestration.workflows.verified_agent import VerifiedAgentWorkflow

EMERGE_PROMPTS = Path(__file__).parent / "prompts" / "skills"


class EmergeWorkflow(VerifiedAgentWorkflow):
    verification_documents = EMERGE_PROMPTS

    def __init__(self, *, control=None):
        super().__init__()
        self.workflow = AgentWorkflow(control=control)
        self.control_settings = self.workflow.control_settings
        self.requires_verification = control is None

    def bind_controller(self, controller):
        self.workflow.bind_controller(controller)

    def run(self, context):
        if self.workflow.controller is not None:
            return self.workflow.run(context)
        return super().run(context)
