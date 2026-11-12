"""Observe, compile a tool decision, execute its path, then check fresh feedback."""


class MotionPlanningWorkflow:
    context_kind = "motion_planning"

    def run(self, context):
        while not context.done():
            observation = context.observe()
            plan = context.decide(observation)
            if not context.execute(plan):
                break
