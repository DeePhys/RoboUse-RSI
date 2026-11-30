"""Request a chunk, execute its valid prefix and replan from the resulting state."""

from robouse_rsi.core.workflows import ActionChunkContext


class ActionChunkWorkflow:
    context_kind = "action_chunks"

    def run(self, context: ActionChunkContext):
        context.start()
        while not context.ended():
            if context.budget_exhausted():
                return context.finish(budget_exhausted=True)
            proposal = context.propose()
            context.execute(proposal)
        return context.finish()
