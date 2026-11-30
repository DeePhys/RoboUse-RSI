"""Apply workflow checks at tool boundaries and return their evidence to the agent."""

from dataclasses import replace

from robouse_rsi.core.decisions import ToolOutcome


class GuardedTools:
    def __init__(self, tools, controller, observe, *, context):
        self.tools, self.controller, self.observe = tools, controller, observe
        self.context = context

    def specifications(self):
        return self.tools.specifications()

    def resolve(self, call):
        spec, handler = self.tools.resolve(call)

        def execute(arguments, context):
            motion = spec.effect in ("motion", "policy")
            blocked = self.controller.before_tool(spec.name, arguments, context) if motion else None
            if blocked is not None:
                result = blocked
            else:
                before = self.observe().step
                try:
                    result = handler(arguments, context)
                except Exception as exc:
                    result = ToolOutcome(
                        "error",
                        self.observe().step - before,
                        {"error_type": type(exc).__name__, "error": str(exc)},
                    )
                if motion:
                    result = self.controller.after_tool(result)
            if self.context is not None:
                result = replace(result, data={**result.data, "workflow": self.context()})
            return result

        return spec, execute
