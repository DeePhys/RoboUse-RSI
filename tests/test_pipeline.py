import tempfile
import unittest
from pathlib import Path

from robouse_rsi.config.pipeline import PipelineConfig
from robouse_rsi.context.assembly.strategies import ICLContextStrategy
from robouse_rsi.context.memory.episode import EpisodeInteractionMemory
from robouse_rsi.context.selection.interaction import UniformInteractionSelector
from robouse_rsi.core.types import (
    Action,
    ActionChunk,
    EpisodeResult,
    ExecutionReceipt,
    Interaction,
    MonitorResult,
    Observation,
)
from robouse_rsi.evaluation.detection.pipeline import MonitorInput, MonitorPipeline
from robouse_rsi.execution.actions.episode import EpisodeRunner
from robouse_rsi.integrations.benchmarks.codecs.robotwin import RoboTwinCodec
from robouse_rsi.orchestration.assembly.pipeline import build_context, build_memory


def interaction(step: int) -> Interaction:
    observation = Observation("task", step)
    result = Observation("task", step + 1)
    action = ActionChunk((Action("arm", "move", {"step": step}),))
    receipt = ExecutionReceipt(1, 1, "completed", final_step=step + 1)
    return Interaction(observation, action, receipt, result)


class OneStepBenchmark:
    def __init__(self):
        self.executed = 0
        self.step = 0

    def reset(self):
        self.step = 0

    def get_obs(self):
        return {"instruction": "move", "step": self.step}

    def take_action(self, action):
        self.executed += 1
        self.step += 1

    def is_episode_end(self):
        return self.step >= 1


class OfficialCodec:
    def reset(self, environment, **options):
        environment.reset(**options)

    def observe(self, environment):
        return self.observation(environment.get_obs())

    def observation(self, raw):
        return Observation(raw["instruction"], raw["step"])

    def execute(self, environment, chunk):
        for action in chunk.actions:
            environment.take_action(action)
        return ExecutionReceipt(
            len(chunk.actions), len(chunk.actions), "completed", final_step=environment.step
        )

    def episode_done(self, environment):
        return environment.is_episode_end()

    def result(self, environment):
        return EpisodeResult(True, environment.step, "completed")

    def action_schema(self, environment):
        return {"command": "move"}


class RecordingAgent:
    def __init__(self):
        self.contexts = []

    def predict_actions(self, context):
        self.contexts.append(context)
        return ActionChunk((Action("arm", "move"),))


class FailingMonitor:
    name = "failure"

    def evaluate(self, request: MonitorInput):
        return MonitorResult(
            status="failure",
            reason="blocked",
            source=self.name,
            recommended_action="replan",
        )


class PipelineTests(unittest.TestCase):
    def test_robotwin_codec_uses_official_take_action_signature(self):
        class Environment:
            take_action_cnt = 0
            step_lim = 10

            def take_action(self, action, action_type):
                self.last_call = (action, action_type)
                self.take_action_cnt += 1

            def check_success(self):
                return False

        environment = Environment()
        chunk = ActionChunk((Action("dual_arm", "delta_ee", {"value": [1, 2, 3]}),))
        receipt = RoboTwinCodec().execute(environment, chunk)
        self.assertEqual(environment.last_call, ([1, 2, 3], "delta_ee"))
        self.assertEqual(receipt.executed, 1)

    def test_anchored_memory_keeps_boundaries_and_latest(self):
        records = tuple(interaction(step) for step in range(10))
        selected = UniformInteractionSelector().select(records, 4)
        self.assertEqual([item.observation.step for item in selected], [0, 3, 6, 9])

    def test_icl_only_episode_skips_monitoring(self):
        benchmark = OneStepBenchmark()
        agent = RecordingAgent()
        memory = EpisodeInteractionMemory(UniformInteractionSelector(), 12)
        result = EpisodeRunner(
            environment=benchmark,
            codec=OfficialCodec(),
            policy=agent,
            context=ICLContextStrategy(),
            memory=memory,
            monitor=MonitorPipeline("off", (FailingMonitor(),)),
        ).run()
        self.assertTrue(result.success)
        self.assertEqual(len(memory.records()), 1)
        self.assertEqual(
            agent.contexts[0].metadata["grammar"], "observation -> action -> receipt -> observation"
        )
        self.assertEqual(memory.records()[0].monitor_events, ())

    def test_passive_monitor_cannot_interrupt(self):
        benchmark = OneStepBenchmark()
        memory = EpisodeInteractionMemory(UniformInteractionSelector(), 12)
        EpisodeRunner(
            environment=benchmark,
            codec=OfficialCodec(),
            policy=RecordingAgent(),
            context=ICLContextStrategy(include_monitor_events=True),
            memory=memory,
            monitor=MonitorPipeline("passive", (FailingMonitor(),)),
        ).run()
        self.assertEqual(benchmark.executed, 1)
        self.assertEqual(len(memory.records()[0].monitor_events), 2)

    def test_pipeline_config_defaults_to_full_history_icl(self):
        config = PipelineConfig.load("robouse_rsi/config/profiles/icl_only.json")
        self.assertEqual(config.environment()["SCREEN"], "0")
        self.assertEqual(config.environment()["MAX_INTERVENTIONS"], "0")
        self.assertEqual(config.environment()["ENGINE"], "api")
        self.assertEqual(config.environment()["MODEL"], "gpt-6-astra")
        self.assertEqual(config.command_arguments()[:2], ["icl", "deposit_coin:0:0"])
        self.assertEqual(config.environment()["ROBOUSE_RSI_BENCHMARK"], "robodojo")
        self.assertEqual(build_context(config).name, "icl")
        self.assertIsNone(build_memory(config).capacity)

    def test_config_rejects_intervention_without_monitor(self):
        source = Path(tempfile.mkdtemp()) / "invalid.json"
        source.write_text(
            '{"benchmark":{"name":"robodojo"},"agent":{"policy_family":"pi05"},"context":{"strategy":"direct"},'
            '"memory":{"strategy":"recent","capacity":1},"monitor":{"mode":"off"},'
            '"intervention":{"enabled":true}}'
        )
        with self.assertRaises(ValueError):
            PipelineConfig.load(source)


if __name__ == "__main__":
    unittest.main()
