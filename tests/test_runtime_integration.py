import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from openrsi.runtime.main import ROOT, run
from openrsi.benchmark.main import run as run_benchmark
from openrsi.cli.main import main
from openrsi.failure_detection.screener import detect
from openrsi.failure_detection.types import FailureDetectionInput


class RuntimeIntegrationTests(unittest.TestCase):
    def test_cli_only_routes_method_and_arguments(self):
        with patch("openrsi.cli.main.run", return_value=7) as benchmark_run:
            self.assertEqual(main(["run", "pi05", "--dry-run"]), 7)
        benchmark_run.assert_called_once_with("run", ["pi05", "--dry-run"])

    def test_runtime_owns_process_start(self):
        with patch("openrsi.runtime.main.subprocess.run") as process:
            process.return_value.returncode = 0
            self.assertEqual(run("summary", []), 0)
        command = process.call_args.args[0]
        self.assertEqual(command[:2], ["bash", str(ROOT / "openrsi/runtime/run.sh")])
        self.assertEqual(command[2:], ["summary"])

    def test_dry_run_needs_no_simulator(self):
        completed = subprocess.run(
            [sys.executable, "-m", "openrsi.cli.main", "run", "pi05", "--dry-run"],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("openrsi/failure_detection/driver.sh", completed.stdout)

    def test_failure_detector_uses_standard_contract(self):
        request = FailureDetectionInput(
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
        with patch("openrsi.failure_detection.screener.screen", return_value=raw):
            result = detect(request)
        self.assertTrue(result.failed)
        self.assertEqual(result.confidence, 0.8)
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
        benchmark = ROOT / "openrsi" / "benchmark"
        self.assertFalse(forbidden & {path.name for path in benchmark.iterdir()})
        self.assertFalse((benchmark / "simulation").exists())
        self.assertFalse((benchmark / "episode_sets").exists())
        self.assertFalse((benchmark / "harness.py").exists())
        self.assertFalse((benchmark / "snapshot_bridge.py").exists())

    def test_recovery_uses_explicit_names(self):
        recovery = ROOT / "openrsi" / "intervention" / "recovery"
        for path in recovery.glob("*.py"):
            source = path.read_text()
            self.assertNotIn("cf_branch", source, path)
            self.assertNotIn("_cf_", source, path)

    def test_benchmark_main_owns_simulator_launch(self):
        with patch("openrsi.benchmark.main.subprocess.run") as process:
            process.return_value.returncode = 0
            self.assertEqual(run_benchmark(["robodojo", "--task_name", "deposit_coin"]), 0)
        self.assertEqual(
            process.call_args.args[0][:2],
            ["bash", str(ROOT / "third_party/RoboDojo/scripts/eval_policy.sh")],
        )

    def test_robotwin_uses_official_evaluation_entrypoint(self):
        with patch("openrsi.benchmark.main.subprocess.run") as process:
            process.return_value.returncode = 0
            self.assertEqual(run_benchmark(["robotwin", "multitask"]), 0)
        self.assertEqual(
            process.call_args.args[0][:3],
            ["bash", str(ROOT / "third_party/RoboTwin/scripts/eval_policy.sh"), "multitask"],
        )


if __name__ == "__main__":
    unittest.main()
