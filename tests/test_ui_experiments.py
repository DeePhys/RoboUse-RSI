"""Finite owned jobs, browser request boundaries and method-state projection."""

import json
import os
import signal
import sys
import threading
import time
from http.client import HTTPConnection
from pathlib import Path

import pytest

from robouse_rsi.runtime.launch.experiments import ExperimentLauncher
from robouse_rsi.runtime.recording import ExperimentRecorder
from robouse_rsi.ui.server import DashboardServer


def launcher(tmp_path, source="print('experiment')", timeout=5):
    manifest = tmp_path / "launch.json"
    manifest.write_text(
        json.dumps(
            {
                "log_root": "launch-logs",
                "experiments": [
                    {
                        "id": "probe",
                        "label": "Probe",
                        "cwd": str(tmp_path),
                        "argv": [sys.executable, "-u", "-c", source],
                        "timeout_seconds": timeout,
                        "env": {"PRIVATE_VALUE": "must-not-reach-browser"},
                    }
                ],
            }
        )
    )
    return ExperimentLauncher(manifest)


def wait_for(launch, statuses):
    until = time.monotonic() + 10
    while time.monotonic() < until:
        view = launch.view()["job"]
        if view["status"] in statuses:
            return view
        time.sleep(0.02)
    pytest.fail(str(launch.view()))


def test_job_completion_timeout_and_preserved_output(tmp_path):
    launch = launcher(tmp_path)
    try:
        assert "PRIVATE_VALUE" not in json.dumps(launch.view())
        with pytest.raises(ValueError, match="Unknown"):
            launch.start("arbitrary command")
        launch.start("probe")
        job = wait_for(launch, {"completed"})
        assert (launch.root / job["log"]).read_text().strip() == "experiment"
        receipt = launch.root / Path(job["log"]).with_suffix(".json")
        assert json.loads(receipt.read_text())["returncode"] == 0
        assert json.loads((launch.root / "latest-job.json").read_text())["returncode"] == 0
    finally:
        launch.close()
    launch = launcher(tmp_path, "import time; print('partial', flush=True); time.sleep(30)", 0.3)
    try:
        launch.start("probe")
        wait_for(launch, {"running"})
        with pytest.raises(ValueError, match="already running"):
            launch.start("probe")
        job = wait_for(launch, {"timeout"})
        assert "partial" in (launch.root / job["log"]).read_text()
    finally:
        launch.close()


def test_cancel_and_close_release_owned_process(tmp_path):
    launch = launcher(tmp_path, "import time; time.sleep(30)")
    launch.start("probe")
    wait_for(launch, {"running"})
    process = launch.process
    launch.cancel()
    wait_for(launch, {"cancelled"})
    assert process.poll() is not None
    launch.start("probe")
    wait_for(launch, {"running"})
    process = launch.process
    launch.close()
    assert process.poll() is not None
    assert launch.view()["job"]["status"] == "cancelled"
    with pytest.raises(ValueError, match="closed"):
        launch.start("probe")


@pytest.mark.skipif(sys.platform != "linux", reason="Linux process-group ownership")
def test_cancel_reaps_owned_group_when_leader_exits_before_child(tmp_path):
    child_source = (
        "import os, signal, time; from pathlib import Path; "
        "signal.signal(signal.SIGINT, signal.SIG_IGN); "
        "Path('child.pid').write_text(str(os.getpid())); time.sleep(60)"
    )
    launch = launcher(
        tmp_path,
        (
            "import subprocess, sys, time; "
            f"subprocess.Popen([sys.executable, '-c', {child_source!r}]); time.sleep(60)"
        ),
        timeout=60,
    )
    child = None
    try:
        launch.start("probe")
        ready = tmp_path / "child.pid"
        until = time.monotonic() + 5
        while not ready.exists() and time.monotonic() < until:
            time.sleep(0.02)
        child = int(ready.read_text())
        launch.cancel()
        wait_for(launch, {"cancelled"})
        until = time.monotonic() + 2
        while time.monotonic() < until:
            status = Path(f"/proc/{child}/stat")
            if not status.exists() or status.read_text().split(") ", 1)[1].startswith("Z"):
                break
            time.sleep(0.02)
        else:
            pytest.fail("Cancelled experiment left its owned child running")
    finally:
        launch.close()
        if child is not None:
            try:
                os.kill(child, signal.SIGKILL)
            except ProcessLookupError:
                pass


def test_http_launch_requires_enabled_same_origin_json_and_projects_state(tmp_path):
    launch = launcher(tmp_path)
    record = ExperimentRecorder(tmp_path / "run", {"task": "probe"})
    episode = record.episode()
    state = episode.directory / "method-state/emerge/view.json"
    state.parent.mkdir(parents=True)
    state.write_text(json.dumps({"mode": "execution", "steps": [{"status": "active"}]}))
    server = DashboardServer(tmp_path, 0, launcher=launch)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    connection = HTTPConnection("127.0.0.1", server.server_port)
    try:
        connection.request(
            "POST", "/api/experiments/start", '{"id":"probe"}', {"Content-Type": "application/json"}
        )
        assert connection.getresponse().status == 403
        connection.close()
        connection = HTTPConnection("127.0.0.1", server.server_port)
        connection.request(
            "POST",
            "/api/experiments/start",
            '{"id":"probe"}',
            {"Content-Type": "application/json", "Origin": server.url},
        )
        response = connection.getresponse()
        assert response.status == 200
        assert json.loads(response.read())["id"] == "probe"
        connection.request("GET", "/api/events?run=run")
        value = json.loads(connection.getresponse().read())
        assert value["method_state"]["emerge"]["steps"][0]["status"] == "active"
        assert value["method_state"]["episode"] == episode.directory.name
    finally:
        connection.close()
        server.shutdown()
        server.server_close()
        launch.close()
        record.close()
