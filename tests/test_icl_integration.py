"""Offline contracts and real subprocess smoke tests; no model or simulator."""

import json
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from agent.llm_client import provider_profile
from benchmark.env_wrapper import collect_result
from config.settings import ROOT, RunConfig
from robot.policy import RoboICLPolicy
from runtime.monitor import run
from runtime.state import write_json


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="openrsi test ")
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.config = RunConfig(
            task="deposit_coin",
            model="test-model",
            data_root=self.root / "data",
            sim_python=Path(sys.executable),
            policy_python=Path(sys.executable),
        )

    def record_episode(self, native=None, status="scored", arguments=None):
        episode = self.root / "native" / "episode"
        episode.mkdir(parents=True)
        write_json(episode / "run.json", {"arguments": arguments or self.config.to_dict()})
        write_json(episode / "status.json", {"status": status, "returncode": 0})
        if native is not None:
            write_json(episode / "result.json", native)
        return episode

    @staticmethod
    def native(success=False, layout=0):
        return {
            "eval_time": 1,
            "score": 100 if success else 20,
            "details": {"0": {"layout_id": layout, "success": success}},
        }

    def test_configuration_resolves_relative_paths_without_resolving_python_symlink(self):
        interpreter = self.root / "python"
        interpreter.symlink_to(sys.executable)
        data = self.config.to_dict()
        data.update(data_root="data", policy_python="python")
        write_json(self.root / "config.json", data)
        config = RunConfig.load(self.root / "config.json")
        self.assertEqual(config.policy_python, interpreter)
        self.assertEqual(config.data_root, self.root / "data")

    def test_configuration_rejects_unknown_keys_and_invalid_modes(self):
        for change in (
            {"api_key": "do-not-store"},
            {"shots": True},
            {"task": "../task"},
            {"shots": 0, "reference": "somewhere"},
            {"seed": -1},
            {"data_root": None},
            {"source_root": None},
        ):
            with self.subTest(change=change):
                write_json(self.root / "config.json", self.config.to_dict() | change)
                with self.assertRaises(ValueError):
                    RunConfig.load(self.root / "config.json")

    def test_provider_does_not_silently_use_upstream_relay(self):
        original = {"endpoint": "https://relay.example/v1/responses", "api_mode": "responses"}
        self.assertNotIn("endpoint", provider_profile(original, None))
        self.assertEqual(original["endpoint"], "https://relay.example/v1/responses")
        endpoint = "https://api.example/v1/responses"
        self.assertEqual(provider_profile(original, endpoint)["endpoint"], endpoint)
        for bad in (
            "https://key@api.example/v1/responses",
            "https://api.example/v1/responses?key=x",
            "https://api.example/v1/chat/completions",
        ):
            with self.assertRaises(ValueError):
                provider_profile(original, bad)

    def test_upstream_profiles_preserve_one_shot_and_history_contracts(self):
        with patch.dict(os.environ, {}, clear=True):
            description = RoboICLPolicy(self.config).describe()
            self.assertEqual(description["history"]["train_chunk_count"], 12)
            self.assertEqual(description["history"]["live_anchor_count"], 12)
            self.assertTrue(description["history"]["live_retain_latest"])
            self.assertEqual(description["profile"]["model"], "test-model")
            self.assertNotIn("endpoint", description["profile"])
            self.assertTrue(
                description["reference"].endswith("reference_1shot_train12_endpoint_h5")
            )
            zero = RoboICLPolicy(replace(self.config, shots=0)).describe()
            self.assertIsNone(zero["reference"])
            self.assertEqual(zero["history"]["train_chunk_count"], 0)
            self.assertEqual(zero["history"]["live_anchor_count"], 25)

    def test_source_revision_mismatch_is_rejected(self):
        policy = RoboICLPolicy(self.config)
        policy.expected_commit = "0" * 40
        with self.assertRaisesRegex(ValueError, "differs from pinned"):
            policy.describe()

    def test_unknown_task_and_unpublished_one_shot_are_rejected(self):
        for task in ("not_a_task", "general_pickup"):
            with self.subTest(task=task), self.assertRaises(ValueError):
                RoboICLPolicy(replace(self.config, task=task)).describe()

    def test_command_preserves_paths_and_selects_native_mode(self):
        policy = RoboICLPolicy(replace(self.config, data_root=self.root / "data with spaces"))
        command = policy.command(self.root / "profile.json", self.root / "native", "check")
        self.assertEqual(command[-1], "--dry-run")
        self.assertEqual(command[command.index("--data-root") + 1], str(policy.config.data_root))
        self.assertNotIn("--capture-only", command)
        self.assertIn("--capture-only", policy.command(self.root / "p", self.root / "n", "capture"))

    def test_native_task_failure_is_a_completed_scored_run(self):
        self.record_episode(self.native(success=False))
        result = collect_result(self.root / "native", self.config, 0, "run")
        self.assertTrue(result["completed"])
        self.assertTrue(result["scored"])
        self.assertIs(result["success"], False)

    def test_native_success_with_policy_error_remains_scored_but_incomplete(self):
        self.record_episode(
            self.native(success=True) | {"policy_error": {"message": "transport failed"}},
            status="scored_with_error",
        )
        result = collect_result(self.root / "native", self.config, 0, "run")
        self.assertFalse(result["completed"])
        self.assertTrue(result["scored"])
        self.assertTrue(result["success"])

    def test_exit_zero_without_score_does_not_mean_success(self):
        self.record_episode()
        result = collect_result(self.root / "native", self.config, 0, "run")
        self.assertFalse(result["completed"])
        self.assertIsNone(result["success"])

    def test_wrong_layout_and_wrong_episode_identity_are_rejected(self):
        episode = self.record_episode(self.native(layout=1))
        self.assertEqual(
            collect_result(self.root / "native", self.config, 0, "run")["status"], "invalid_result"
        )
        write_json(episode / "result.json", self.native())
        write_json(episode / "run.json", {"arguments": self.config.to_dict() | {"seed": 99}})
        self.assertEqual(
            collect_result(self.root / "native", self.config, 0, "run")["status"], "invalid_result"
        )

    def test_capture_is_never_scored(self):
        self.record_episode(status="capture_complete_no_api")
        result = collect_result(self.root / "native", self.config, 0, "capture")
        self.assertTrue(result["completed"])
        self.assertFalse(result["scored"])
        self.assertIsNone(result["success"])

    def fake_runner(self, body):
        source = self.root / "fake upstream"
        (source / "roboicl").mkdir(parents=True)
        (source / "roboicl/run.py").write_text(
            "import json, pathlib, sys\n"
            "args = sys.argv[1:]\n"
            "root = pathlib.Path(args[args.index('--results-root') + 1])\n" + body
        )
        policy = RoboICLPolicy(replace(self.config, source_root=source))
        return policy

    def test_subprocess_preflight_preserves_argv_log_and_status(self):
        policy = self.fake_runner("assert '--dry-run' in args\nprint('upstream checked')\n")
        output = self.root / "run output"
        with patch.object(policy, "describe", return_value={"profile": {}}):
            result = run(policy, output, "check")
            self.assertTrue(result["completed"])
            self.assertIsNone(result["success"])
            self.assertIn("upstream checked", (output / "runner.log").read_text())
            invocation = json.loads((output / "invocation.json").read_text())
            self.assertEqual(
                invocation["command"][2], str(policy.config.source_root / "roboicl/run.py")
            )
            with self.assertRaises(FileExistsError):
                run(policy, output, "check")

    def test_subprocess_failure_is_recorded_without_false_success(self):
        policy = self.fake_runner("print('missing dependency')\nsys.exit(7)\n")
        with patch.object(policy, "describe", return_value={"profile": {}}):
            result = run(policy, self.root / "failed", "check")
        self.assertEqual(result["returncode"], 7)
        self.assertFalse(result["completed"])

    def test_real_subprocess_native_result_is_collected(self):
        policy = self.fake_runner(
            "episode = root / 'episode'\nepisode.mkdir(parents=True)\n"
            f"(episode/'run.json').write_text({json.dumps({'arguments': self.config.to_dict()})!r})\n"
            f"(episode/'status.json').write_text({json.dumps({'status': 'scored', 'returncode': 0})!r})\n"
            f"(episode/'result.json').write_text({json.dumps(self.native(success=True))!r})\n"
        )
        output = self.root / "scored"
        with (
            patch.object(
                policy,
                "describe",
                return_value={"profile": {"endpoint": "https://api.example/v1/responses"}},
            ),
            patch.dict(os.environ, {"ASTRA_API_KEY": "test-secret-never-persist"}),
        ):
            result = run(policy, output)
        self.assertTrue(result["completed"])
        self.assertTrue(result["success"])
        for path in output.glob("*.json"):
            self.assertNotIn("test-secret-never-persist", path.read_text())

    def test_interruption_forwards_termination_and_restores_handlers(self):
        policy = self.fake_runner("pass\n")
        previous = signal.getsignal(signal.SIGTERM)
        with (
            patch.object(policy, "describe", return_value={"profile": {}}),
            patch("runtime.monitor.subprocess.Popen") as popen,
        ):
            child = popen.return_value
            child.wait.side_effect = [KeyboardInterrupt, 0]
            child.poll.return_value = None
            result = run(policy, self.root / "interrupted", "check")
            child.send_signal.assert_called_once_with(signal.SIGTERM)
        self.assertEqual(result["status"], "interrupted")
        self.assertFalse(result["completed"])
        self.assertEqual(signal.getsignal(signal.SIGTERM), previous)

    def test_cli_plan_runs_without_third_party_python_dependencies(self):
        call = subprocess.run(
            [sys.executable, "-m", "cli.main", "plan", "--config", "config/roboicl.example.json"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(call.returncode, 0, call.stderr)
        self.assertEqual(json.loads(call.stdout)["integration"], "upstream_episode_runner")


if __name__ == "__main__":
    unittest.main()
