# Adapted from HexaShell (Apache-2.0) by RoboUse-RSI contributors.

"""Run persistent code cells with tool feedback and a bounded image history."""

from robouse_rsi.core.workflows import RobotCellContext


class RobotCellsWorkflow:
    context_kind = "robot_cells"

    def run(self, context: RobotCellContext):
        while not context.over:
            if context.budget_exhausted():
                return "call_budget"
            calls = context.next_calls()
            if not calls:
                context.nudge()
                continue
            context.begin_tools()
            for call in calls:
                context.feedback(call, self.answer(context, call))
            context.end_tools()
            if context.finished:
                break
        return "completed"

    def answer(self, context: RobotCellContext, call):
        return context.answer(call)
