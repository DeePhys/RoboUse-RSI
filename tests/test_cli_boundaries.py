import json
import signal
import socket
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from robouse_rsi.runtime.launch.ports import wait_for_port
from robouse_rsi.runtime.recording.evidence import save_advance
from robouse_rsi.utils.paths import PROJECT_ROOT


@pytest.mark.parametrize("startup_error", [False, True])
def test_method_dispatch_supplies_isaaclab_arguments(monkeypatch, startup_error):
    from robouse_rsi.cli.commands import run as run_commands
    from robouse_rsi.cli.main import main
    from robouse_rsi.runtime.hosts import robodojo, robodojo_imports

    outer_arguments = ["robouse_rsi", "methods", "run", "spotter"]
    monkeypatch.setattr(sys, "argv", outer_arguments)
    monkeypatch.setattr(run_commands, "validate_runtime", lambda: None)
    monkeypatch.setattr(robodojo_imports, "configure_imports", lambda mode: None)

    def add_arguments(parser):
        # IsaacLab inspects process arguments before adding its own flags.
        known, _ = parser.parse_known_args()
        assert known.task == "general_pickup"
        parser.add_argument("--headless", action="store_true")
        parser.add_argument("--enable_cameras", action="store_true")
        parser.add_argument("--kit_args")

    app = ModuleType("isaaclab.app")
    app.AppLauncher = SimpleNamespace(add_app_launcher_args=add_arguments)
    monkeypatch.setitem(sys.modules, "isaaclab", ModuleType("isaaclab"))
    monkeypatch.setitem(sys.modules, "isaaclab.app", app)

    def launch(options):
        assert options.task == "general_pickup"
        assert options.rollout == "supervised"
        assert options.headless and options.enable_cameras
        assert options.reviewer_config.is_file()
        assert "--task" in sys.argv and "methods" not in sys.argv
        if startup_error:
            raise RuntimeError("Simulator startup failed")
        return 37

    monkeypatch.setattr(robodojo, "run_from_options", launch)
    if startup_error:
        with pytest.raises(RuntimeError, match="Simulator startup failed"):
            main(["methods", "run", "spotter"])
    else:
        assert main(["methods", "run", "spotter"]) == 37
    assert sys.argv is outer_arguments


def test_truth_is_separate_and_never_returned(tmp_path):
    image = [[[12, 34, 56]]]
    response = {
        "truth": {"secret_score": 1},
        "frames": [{"primary": image}],
        "frame_steps": [10],
        "committed_timestep": 10,
        "max_steps": 100,
        "telemetry": {"eef_now": [1, 2, 3], "chunks": []},
    }
    public = save_advance(response, tmp_path / "frames", tag="w0", truth_dir=tmp_path / "truth")
    assert "truth" not in public and "secret_score" not in json.dumps(public)
    assert "telemetry" not in public and "frames" not in public
    assert response["truth"] == {"secret_score": 1}  # caller's record is unchanged
    assert json.loads((tmp_path / "truth/truth_w0.json").read_text())["secret_score"] == 1
    assert Path(public["montage"]).is_file()
    text = Path(public["telemetry_file"]).read_text()
    assert "10 of 100" in text and "16 steps" not in text
    assert "secret_score" not in text


def test_truth_directory_rejected_before_writes_even_via_symlink(tmp_path):
    frames = tmp_path / "frames"
    frames.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(frames, target_is_directory=True)
    with pytest.raises(ValueError, match="must not be inside"):
        save_advance({"truth": {"score": 1}}, frames, tag="w", truth_dir=alias / "truth")
    assert list(frames.iterdir()) == []


def test_missing_motion_is_not_reported_as_stall():
    from robouse_rsi.evaluation.detection.telemetry import cartesian_telemetry_findings

    assert cartesian_telemetry_findings([{"cmd_dpos_cm": [4, 0, 0]}]) == []
    findings = cartesian_telemetry_findings([{"cmd_dpos_cm": [4, 0, 0], "moved_cm": 0.2}])
    assert findings[0].label == "command_motion_discrepancy"


def test_occupied_port_does_not_terminate_listener():
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        with pytest.raises(TimeoutError, match="left running"):
            wait_for_port("127.0.0.1", port, timeout=0)
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            client, _ = listener.accept()
            client.close()
    wait_for_port("127.0.0.1", port, timeout=0)


def test_owned_process_cleanup_leaves_foreign_child_alive():
    from robouse_rsi.runtime.launch.processes import owned_process

    foreign = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    old = signal.getsignal(signal.SIGTERM)
    try:
        with owned_process([sys.executable, "-c", "import time; time.sleep(60)"]) as owned:
            assert owned.poll() is None
        assert owned.poll() is not None
        assert foreign.poll() is None
        assert signal.getsignal(signal.SIGTERM) is old
    finally:
        foreign.terminate()
        foreign.wait(timeout=5)


def test_shell_child_cleanup_is_scoped():
    script = """
source "$1"
sleep 60 & owned=$!
sleep 60 & foreign=$!
trap 'kill "$owned" "$foreign" 2>/dev/null || true' EXIT
stop_child "$owned"
kill -0 "$foreign" || exit 9
kill -0 "$owned" 2>/dev/null && exit 10
kill "$foreign"
wait "$foreign" 2>/dev/null || true
trap - EXIT
"""
    result = subprocess.run(
        [
            "bash",
            "-c",
            script,
            "test",
            str(PROJECT_ROOT / "robouse_rsi/runtime/launch/children.sh"),
        ],
        timeout=10,
    )
    assert result.returncode == 0


def test_icl_batch_preview_is_configurable_and_has_no_writes(tmp_path):
    from robouse_rsi.config.runtime.icl_batch import ICLBatchConfig
    from robouse_rsi.runtime.launch.icl_batch import run_batch

    output = tmp_path / "batch"
    result = run_batch(
        ICLBatchConfig(task="pick", model="test-model", horizon=7), output=output, dry_run=True
    )
    assert not output.exists()
    assert result["profile"]["adaptive_horizon_overrides"] == {"pick": 7}
    assert result["profile"]["harness_overrides"]["execute_horizon"] == 7
    assert result["profile"]["model"] == "test-model"
    assert "pick" in result["command"]


def test_icl_batch_stops_on_failure_and_records_exit(monkeypatch, tmp_path):
    from robouse_rsi.config.runtime.icl_batch import ICLBatchConfig
    from robouse_rsi.runtime.launch import icl_batch

    calls = []

    def fail(command, **kwargs):
        calls.append(command)
        return 7

    monkeypatch.setattr(icl_batch, "run_process", fail)
    assert icl_batch.run_batch(ICLBatchConfig(episodes=3), output=tmp_path) == 7
    destination = Path((tmp_path / "latest-batch.txt").read_text().strip())
    assert (destination / "episode-1.exit-code").read_text().strip() == "7"
    assert not (destination / "episode-2.log").exists()
    assert len(calls) == 1


def test_paired_summary_ignores_incomplete_live_row(tmp_path):
    from robouse_rsi.evaluation.comparison.paired import summarize

    path = tmp_path / "test/20261104-143052-s0/results.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text('{"control_success":true,"treatment_success":null}\n{"partial"')
    (line,) = summarize(tmp_path, "test")
    assert "1 episodes" in line and "control 100.0% (1/1)" in line
    assert "paired 0/1" in line and "treatment" not in line


def test_paired_summary_compares_only_jointly_scored_episodes(tmp_path):
    from robouse_rsi.evaluation.comparison.paired import summarize

    path = tmp_path / "test/run/results.jsonl"
    path.parent.mkdir(parents=True)
    scores = [(True, True), (False, True), (True, False), (False, None), (None, True)]
    path.write_text(
        "".join(
            json.dumps({"control_success": c, "treatment_success": t}) + "\n" for c, t in scores
        )
    )
    (line,) = summarize(tmp_path, "test")
    assert line.split(" | ")[1:] == [
        "control 50.0% (2/4)",
        "treatment 75.0% (3/4)",
        "paired 3/5",
        "paired control 66.7% (2/3)",
        "paired treatment 66.7% (2/3)",
        "gains 1",
        "losses 1",
    ]


def test_cli_previews():
    for command in [
        [sys.executable, "-m", "robouse_rsi", "run", "pi05", "--dry-run"],
        [
            sys.executable,
            "-m",
            "robouse_rsi",
            "icl-batch",
            "1",
            "xhigh",
            "anchored",
            "10",
            "--dry-run",
        ],
        [sys.executable, "-m", "robouse_rsi.cli.main", "health", "--help"],
        [sys.executable, "-m", "robouse_rsi", "serve", "environment", "--help"],
    ]:
        result = subprocess.run(
            command, cwd=PROJECT_ROOT, capture_output=True, text=True, timeout=10
        )
        assert result.returncode == 0, result.stderr
