"""Coordinate an external policy process with main-thread benchmark actions."""

from typing import Protocol


class NativePolicyContext(Protocol):
    def start(self): ...
    def ended(self) -> bool: ...
    def next_action(self): ...
    def execute(self, action): ...
    def finish(self): ...


class NativePolicyWorkflow:
    context_kind = "native_policy"

    def run(self, context: NativePolicyContext):
        context.start()
        while not context.ended():
            action = context.next_action()
            if action is not None:
                context.execute(action)
        return context.finish()
