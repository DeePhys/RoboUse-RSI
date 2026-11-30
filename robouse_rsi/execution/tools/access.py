"""Restrict a shared tool collection for one caller without copying its handlers."""

from robouse_rsi.execution.interfaces import ToolAccess


class ToolView:
    def __init__(self, tools: ToolAccess, names):
        self.tools = tools
        self.names = frozenset(names)
        unknown = self.names - {spec.name for spec in tools.specifications()}
        if unknown:
            raise ValueError(f"Unbound tools: {sorted(unknown)}")

    def specifications(self):
        return tuple(spec for spec in self.tools.specifications() if spec.name in self.names)

    def resolve(self, call):
        if call.name not in self.names:
            raise PermissionError(f"Tool is not available to this caller: {call.name}")
        return self.tools.resolve(call)
