"""The frozen HexaShell online loop; tool evolution was not publicly released."""

from openrsi.core.workflows import ShellContext


class HexaShellWorkflow:
    context_kind = "shell"

    def run(self, context: ShellContext):
        context.start()
        while not context.ended():
            command = context.next_command()
            if command is not None:
                context.execute(command)
        return context.finish()
