"""Execute policy chunks through a bound benchmark session and policy client."""

from dataclasses import asdict

from robouse_rsi.core.types import Action, ActionChunk


class BenchmarkPolicyExecution:
    def __init__(self, session, client, config):
        self.session = session
        self.client = client
        self.config = config

    def start(self):
        self.observation = self.session.reset(**self.config.get("reset", {}))
        self.client.reset()

    def ended(self):
        return self.session.is_done()

    def propose(self, turn):
        raw = self.session.native_observation()
        instruction = self.config.get("instruction") or self.observation.instruction
        if self.config["benchmark"] == "robocasa":
            from robouse_rsi.integrations.benchmarks.observations.robocasa import (
                prepare_observation,
            )

            payload = {
                "instruction": instruction,
                "seed": int(self.config.get("seed", 0)) + turn,
                "observation": prepare_observation(raw, self.config.get("flip_images", False)),
            }
        else:
            from robouse_rsi.integrations.models.robotwin_observation import build_policy_request

            payload = build_policy_request(raw, instruction, reset=turn == 0)
        actions = self.client.predict_actions(payload)
        if len(actions) == 0:
            raise ValueError("Policy returned an empty chunk")
        return ActionChunk(
            tuple(Action("robot", "control", {"value": action}) for action in actions)
        )

    def execute(self, chunk):
        self.session.execute(chunk)
        self.observation = self.session.observe()

    def finish(self, turns, *, budget_exhausted):
        result = asdict(self.session.result())
        if budget_exhausted:
            result["status"] = "decision_budget_exhausted"
        result["decisions"] = turns
        return result
