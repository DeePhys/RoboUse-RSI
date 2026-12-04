import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from robouse_rsi.cli.commands.run import benchmark as run_benchmark
from robouse_rsi.cli.dispatch import run
from robouse_rsi.cli.main import main
from robouse_rsi.evaluation.detection.screener import detect
from robouse_rsi.evaluation.detection.types import DetectionInput
from robouse_rsi.utils.paths import PROJECT_ROOT


class RuntimeIntegrationTests(unittest.TestCase):
    def test_cli_only_routes_method_and_arguments(self):
        with patch("robouse_rsi.cli.dispatch.run", return_value=7) as benchmark_run:
            self.assertEqual(main(["run", "pi05", "--dry-run"]), 7)
        benchmark_run.assert_called_once_with("run", ["pi05", "--dry-run"])

    def test_runtime_owns_process_start(self):
        with patch("robouse_rsi.runtime.launch.commands.run_process") as process:
            process.return_value = 0
            self.assertEqual(run("judge", ["--dry-run"]), 0)
        command = process.call_args.args[0]
        self.assertEqual(
            command[:2], ["bash", str(PROJECT_ROOT / "robouse_rsi/runtime/launch/supervision.sh")]
        )
        self.assertEqual(command[2:], ["judge", "--dry-run"])

    def test_dry_run_needs_no_simulator(self):
        completed = subprocess.run(
            [sys.executable, "-m", "robouse_rsi.cli.main", "run", "pi05", "--dry-run"],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("robouse_rsi/runtime/launch/supervision_lane.sh", completed.stdout)

    def test_failure_detector_uses_standard_contract(self):
        request = DetectionInput(
            task="pick cup",
            observation={},
            telemetry="telemetry",
            image=b"image",
            history=(False,),
        )
        raw = {
            "flag": True,
            "risk": 8,
            "rule_hit": False,
            "why": "grasp missed",
            "port": 8301,
            "dt": 0.1,
        }
        with patch("robouse_rsi.evaluation.detection.screener.screen", return_value=raw):
            result = detect(request)
        self.assertTrue(result.detected)
        self.assertEqual(result.category, "failure_risk")
        self.assertIsNone(result.confidence)
        self.assertEqual(result.risk, 8)
        self.assertEqual(result.source, "rule_screener")

    def test_benchmark_contains_only_environment_code(self):
        forbidden = {
            "render_guard.py",
            "robodojo_intervention.py",
            "robotwin_intervention.py",
            "judge_driver_v7.sh",
            "run.sh",
            "failure_factory.py",
            "oracle_retry_predicates.py",
        }
        benchmark = PROJECT_ROOT / "robouse_rsi" / "integrations" / "benchmarks"
        self.assertFalse(forbidden & {path.name for path in benchmark.iterdir()})
        self.assertFalse((benchmark / "simulation").exists())
        self.assertFalse((benchmark / "episode_sets").exists())
        self.assertFalse((benchmark / "harness.py").exists())
        self.assertFalse((benchmark / "snapshot_bridge.py").exists())

    def test_recovery_uses_explicit_names(self):
        recovery = PROJECT_ROOT / "robouse_rsi" / "orchestration" / "recovery"
        self.assertTrue(recovery.is_dir())
        for path in recovery.rglob("*.py"):
            source = path.read_text()
            self.assertNotIn("cf_branch", source, path)
            self.assertNotIn("_cf_", source, path)

    def test_benchmark_main_owns_simulator_launch(self):
        with (
            patch.dict("os.environ", {"ROBODOJO_PYTHON": "/custom/sim51/bin/python"}),
            patch("robouse_rsi.runtime.launch.benchmark.subprocess.run") as process,
        ):
            process.return_value.returncode = 0
            self.assertEqual(run_benchmark(["robodojo", "--task", "deposit_coin"]), 0)
        self.assertEqual(
            process.call_args.args[0][:5],
            ["/custom/sim51/bin/python", "-m", "robouse_rsi.cli.main", "serve", "robodojo"],
        )

    def test_robotwin_uses_official_evaluation_entrypoint(self):
        with (
            patch("robouse_rsi.runtime.launch.benchmark.subprocess.run") as process,
            patch("robouse_rsi.runtime.launch.benchmark.Path.is_file", return_value=False),
        ):
            process.return_value.returncode = 0
            self.assertEqual(
                run_benchmark(["robotwin", "--config", "episode.json", "--output", "result.json"]),
                0,
            )
        self.assertEqual(
            process.call_args.args[0][:5],
            [
                str(PROJECT_ROOT / ".venv/bin/python"),
                "-m",
                "robouse_rsi.cli.main",
                "evaluate",
                "policy",
            ],
        )


if __name__ == "__main__":
    unittest.main()
