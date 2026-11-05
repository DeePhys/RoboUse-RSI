"""EMERGE preset for the shared verified-agent workflow.

Only the currently integrated synchronous verification/recovery subset is covered;
this preset does not imply full paper-level plan, memory or asynchronous behavior.
"""

from openrsi.methods.workflows.verified_agent import VerifiedAgentWorkflow


class EmergeWorkflow(VerifiedAgentWorkflow):
    """Reference preset; runtime binds its explicit prompts and verifier role."""
