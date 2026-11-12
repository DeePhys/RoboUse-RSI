"""EmbodiedEVO uses the shared agent loop with code and knowledge capabilities.

Phase permissions and knowledge publication are configured by settings.json and
Campaign. This method does not introduce a different inner decision loop.
"""

from openrsi.orchestration.workflows.agent import AgentWorkflow

EmbodiedEvoWorkflow = AgentWorkflow
