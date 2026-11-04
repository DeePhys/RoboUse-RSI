"""PyRUA-Lean composes its own primitives in persistent Python cells."""

from openrsi.core.native_policy import NativePolicyContext


class PyRUALeanWorkflow:
    context_kind = "native_policy"

    def run(self, context: NativePolicyContext):
        context.start()
        while not context.ended():
            action = context.next_action()
            if action is not None:
                context.execute(action)
        return context.finish()
