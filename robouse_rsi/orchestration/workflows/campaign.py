"""Configured scene/attempt scheduling, separate from each trial's inner method."""

from robouse_rsi.orchestration.campaign.contracts import CampaignContext


class CampaignWorkflow:
    context_kind = "campaign"

    def run(self, context: CampaignContext):
        for stage in context.stages:
            if context.cancelled():
                break
            if "freeze" in stage:
                context.freeze(stage["freeze"])
                continue
            for attempt in range(stage.get("attempts", 1)):
                if context.cancelled():
                    break
                result = context.trial(stage, attempt)
                if stage.get("stop_on_success", False) and result.success:
                    break
        return context.finish()
