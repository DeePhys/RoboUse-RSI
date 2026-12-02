"""Action-policy flow with configurable pre/post checks and intervention."""

from dataclasses import dataclass

from robouse_rsi.core.workflows import EpisodeContext


@dataclass
class EpisodeWorkflow:
    context_kind = "episode"
    check_before: bool = True
    check_after: bool = True

    def __post_init__(self):
        if type(self.check_before) is not bool or type(self.check_after) is not bool:
            raise ValueError("check_before and check_after must be booleans")

    def run(self, context: EpisodeContext):
        while not context.ended():
            proposed = context.propose()
            pre = context.check("before_execution", proposed) if self.check_before else ()
            trigger = context.actionable(pre)
            if trigger is not None:
                decision = context.intervene(trigger, proposed)
                if decision.terminate:
                    return context.finish(decision.status)
                if decision.action is not None:
                    proposed = decision.action
                elif decision.replan:
                    if not context.request_replan():
                        return context.finish("replan_budget")
                    continue
            interaction = context.execute(proposed, monitor_events=pre)
            post = (
                context.check("after_execution", proposed, interaction) if self.check_after else ()
            )
            context.record(interaction, post)
            if context.ended():
                return context.finish()
            trigger = context.actionable(post)
            if trigger is not None:
                decision = context.intervene(trigger, proposed)
                if decision.terminate:
                    return context.finish(decision.status)
                if decision.action is not None:
                    recovery = context.execute(decision.action, provenance="intervention")
                    context.record(recovery)
        return context.finish()
