"""Window execution, screening, escalation and post-intervention verification."""

from dataclasses import dataclass

from robouse_rsi.core.workflows import WindowContext


@dataclass
class WindowSupervisionWorkflow:
    context_kind = "window_supervision"
    screening: bool = True
    judge_without_screen: bool = False
    screen_every: int = 1
    verify_repairs: bool = True

    def __post_init__(self):
        if any(
            type(value) is not bool
            for value in (self.screening, self.judge_without_screen, self.verify_repairs)
        ):
            raise ValueError("screening, judge_without_screen and verify_repairs must be booleans")
        if self.screening and self.judge_without_screen:
            raise ValueError("judge_without_screen requires screening=false")
        if type(self.screen_every) is not int or self.screen_every < 1:
            raise ValueError("screen_every must be positive")

    def make_gate(self, context):
        """Override to use a different escalation policy without changing execution."""
        return context.make_gate()

    def run(self, context: WindowContext):
        gate = self.make_gate(context)
        pending = None

        def resolve(ticket):
            verdict, snapshot = context.await_screen(ticket)
            context.record_screen(verdict, snapshot)
            escalate = gate.update(verdict)
            if type(escalate) is not bool:
                raise TypeError("Supervision criteria must return a boolean")
            return context.expert(trigger=verdict) if escalate else False

        while not context.ended():
            snapshot = context.window()
            if pending is not None:
                ticket, pending = pending, None
                if resolve(ticket):
                    # This window preceded repair; verification needs the next window.
                    continue
            if context.verification_due:
                context.verification_due = False
                if self.verify_repairs:
                    context.expert(verification=True)
                    continue
            if self.screening and context.windows % self.screen_every == 0:
                asynchronous = context.bounded and not context.ended()
                ticket = context.start_screen(snapshot, asynchronous=asynchronous)
                if asynchronous:
                    pending = ticket
                else:
                    resolve(ticket)
            elif self.judge_without_screen:
                context.expert()
        if pending is not None:
            verdict, _ = context.await_screen(pending)
            context.event("terminal_screen", **verdict)
        if context.verification_due and self.verify_repairs:
            context.event("verification_unavailable", reason="episode_ended_during_repair")
