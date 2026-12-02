"""Run an action-chunk workflow against its execution component."""

from typing import Any, Generic, TypeVar

from robouse_rsi.core.workflows import Workflow
from robouse_rsi.execution.interfaces import ChunkExecution
from robouse_rsi.orchestration.workflows.action_chunks import ActionChunkWorkflow

Chunk = TypeVar("Chunk")


class ActionChunkRunner(Generic[Chunk]):
    """Dispatch workflow operations and count policy decisions, including truncated chunks."""

    def __init__(
        self, execution: ChunkExecution[Chunk], max_turns: int | None = None
    ) -> None:
        if max_turns is not None and (type(max_turns) is not int or max_turns < 1):
            raise ValueError("max_turns must be a positive integer")
        self.execution = execution
        self.max_turns = max_turns
        self.turns = 0

    def run(self, workflow: Workflow | None = None) -> Any:
        """Reset the turn counter and return the result produced by the workflow."""
        if workflow is None:
            workflow = ActionChunkWorkflow()
        if workflow.context_kind != "action_chunks":
            raise ValueError("Expected a workflow with context_kind='action_chunks'")
        self.turns = 0
        return workflow.run(self)

    def start(self) -> None:
        """Initialize the execution component before the first proposal."""
        self.execution.start()

    def ended(self) -> bool:
        """Return whether the execution component has reached a terminal state."""
        return self.execution.ended()

    def budget_exhausted(self) -> bool:
        """Return whether the workflow has requested its last allowed proposal."""
        return self.max_turns is not None and self.turns >= self.max_turns

    def propose(self) -> Chunk:
        """Request one chunk and charge one decision, regardless of the chunk length."""
        if self.budget_exhausted():
            raise RuntimeError(
                "Cannot request another action chunk after the decision budget"
            )
        chunk = self.execution.propose(self.turns)
        self.turns += 1
        return chunk

    def execute(self, chunk: Chunk) -> None:
        """Dispatch a proposal in the format expected by the execution component."""
        self.execution.execute(chunk)

    def finish(self, *, budget_exhausted: bool = False) -> Any:
        """Return the component result with the decision count and budget status."""
        return self.execution.finish(self.turns, budget_exhausted=budget_exhausted)
