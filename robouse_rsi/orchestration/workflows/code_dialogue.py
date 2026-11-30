# Adapted from PyRUA-Lean (Apache-2.0); see THIRD_PARTY_NOTICES.md#pyrua-lean.
"""Tool-dialogue sequencing independent of model transport and code execution."""

from robouse_rsi.core.workflows import CodeDialogueContext


class CodeDialogueWorkflow:
    context_kind = "code_dialogue"

    def __init__(self, nudges=2, max_malformed_streak=3):
        if type(nudges) is not int or nudges < 0:
            raise ValueError("nudges must be nonnegative")
        if type(max_malformed_streak) is not int or max_malformed_streak < 0:
            raise ValueError("max_malformed_streak must be nonnegative")
        self.nudges, self.max_malformed_streak = nudges, max_malformed_streak

    def run(self, context: CodeDialogueContext):
        nudges_left, malformed_streak, post_budget_replies = self.nudges, 0, 1
        while True:
            if context.remaining() <= 0:
                return "timeout"
            if context.over():
                return "completed"
            if context.budget_exhausted() and not context.finished():
                if post_budget_replies <= 0:
                    return "completed"
                post_budget_replies -= 1
            response = context.ask()
            if response is None:
                return (
                    "completed"
                    if context.over()
                    else "timeout"
                    if context.remaining() <= 0
                    else "error"
                )
            calls = context.remember(response)
            if not calls:
                if context.terminal() or nudges_left == 0:
                    return "completed"
                nudges_left -= 1
                context.nudge(nudges_left)
                continue
            malformed = context.execute(calls)
            if context.finished():
                return "completed"
            malformed_streak = malformed_streak + 1 if malformed == len(calls) else 0
            if malformed_streak > self.max_malformed_streak:
                context.warn(
                    f"{malformed_streak} consecutive replies whose tool arguments did not parse"
                )
                return "malformed"
