"""Run an action-chunk workflow against its execution component."""

from robouse_rsi.execution.interfaces import ChunkExecution
from robouse_rsi.orchestration.workflows.action_chunks import ActionChunkWorkflow


class ActionChunkRunner:
    """Dispatch workflow operations and count policy decisions, including truncated chunks."""

    def __init__(self, execution: ChunkExecution, max_turns: int | None = None):
        if max_turns is not None and (type(max_turns) is not int or max_turns < 1):
            raise ValueError("max_turns must be a positive integer")
        self.execution = execution
        self.max_turns = max_turns
        self.turns = 0

    def run(self, workflow=None):
        if workflow is None:
            workflow = ActionChunkWorkflow()
        if workflow.context_kind != "action_chunks":
            raise ValueError("Expected a workflow with context_kind='action_chunks'")
        self.turns = 0
        return workflow.run(self)

    def start(self):
        self.execution.start()

    def ended(self):
        return self.execution.ended()

    def budget_exhausted(self):
        return self.max_turns is not None and self.turns >= self.max_turns

    def propose(self):
        if self.budget_exhausted():
            raise RuntimeError("Cannot request another action chunk after the decision budget")
        chunk = self.execution.propose(self.turns)
        self.turns += 1
        return chunk

    def execute(self, chunk):
        self.execution.execute(chunk)

    def finish(self, *, budget_exhausted=False):
        return self.execution.finish(self.turns, budget_exhausted=budget_exhausted)
