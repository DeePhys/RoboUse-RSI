"""Compatibility entry for older EMERGE deployments; recipes use AgentWorkflow."""

from openrsi.config.execution_features import EMERGE_PROMPTS
from openrsi.orchestration.workflows.agent import AgentWorkflow
from openrsi.orchestration.workflows.verified_agent import VerifiedAgentWorkflow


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
