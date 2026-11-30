"""Coordinate a persistent command session through the shell context."""

from robouse_rsi.core.workflows import ShellContext


class ShellCommandWorkflow:
    context_kind = "shell"

    def run(self, context: ShellContext):
        context.start()
        while not context.ended():
            command = context.next_command()
            if command is not None:
                context.execute(command)
        return context.finish()
