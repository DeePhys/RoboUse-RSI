"""Coordinate an external policy process with main-thread benchmark actions."""

from robouse_rsi.core.native_policy import NativePolicyContext


class NativePolicyWorkflow:
    context_kind = "native_policy"

    def run(self, context: NativePolicyContext):
        context.start()
        while not context.ended():
            action = context.next_action()
            if action is not None:
                context.execute(action)
        return context.finish()
