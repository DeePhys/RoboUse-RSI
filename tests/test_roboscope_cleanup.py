"""Managed episode cleanup must include children that create their own sessions."""

import json
import os
import signal
import socket
import sys
import time

import pytest

from robouse_rsi.evaluation.comparison.acceleration import (
    _ensure_port_free,
    _process,
    _process_identity,
)


def test_port_probe_rejects_live_service_but_allows_previous_connection_time_wait():
    with socket.socket() as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", 0))
        port = server.getsockname()[1]
        server.listen(1)
        with pytest.raises(OSError):
            _ensure_port_free(port)
        with socket.create_connection(("127.0.0.1", port), timeout=2) as client:
            connection, _ = server.accept()
            with connection:
                connection.shutdown(socket.SHUT_WR)
                assert client.recv(1) == b""
    _ensure_port_free(port)


TREE_SCRIPT = """
import json
import os
from pathlib import Path
import subprocess
import sys
import time

role, report, lifetime = sys.argv[1:]
if role == 'parent':
    subprocess.Popen([sys.executable, __file__, 'child', report, lifetime],
                     start_new_session=True)
    time.sleep(float(lifetime))
elif role == 'child':
    leaf = subprocess.Popen([sys.executable, __file__, 'leaf', report, lifetime],
                            start_new_session=True)
    Path(report).write_text(json.dumps({'child': os.getpid(), 'grandchild': leaf.pid}))
    time.sleep(60)
else:
    time.sleep(60)
"""


def _alive(pid):
    identity = _process_identity(pid)
    return identity is not None and identity[2] != "Z"


@pytest.mark.parametrize("parent_exits", [False, True], ids=["running-parent", "exited-parent"])
def test_cleanup_reaps_detached_child_and_grandchild(tmp_path, parent_exits):
    if not os.path.isdir("/proc"):
        pytest.skip("Linux /proc is required by the acceleration process supervisor")
    script = tmp_path / "tree.py"
    script.write_text(TREE_SCRIPT)
    report = tmp_path / "pids.json"
    descendants = {}
    starts = {}
    try:
        with _process(
            [sys.executable, str(script), "parent", str(report), "2" if parent_exits else "60"],
            tmp_path / "tree.log",
            env=dict(os.environ),
        ) as process:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and not report.exists():
                time.sleep(0.05)
            assert report.exists(), "The test's descendant process tree did not start"
            descendants = json.loads(report.read_text())
            assert all(_alive(pid) for pid in descendants.values())
            starts = {pid: _process_identity(pid)[1] for pid in descendants.values()}
            assert all(os.getpgid(pid) == pid for pid in descendants.values())
            if parent_exits:
                assert process.wait(timeout=5) == 0
                assert all(_alive(pid) for pid in descendants.values())
                assert set(descendants.values()) <= set(process._robouse_rsi_descendants)
        assert process.poll() is not None
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and any(_alive(pid) for pid in descendants.values()):
            time.sleep(0.05)
        assert not any(_alive(pid) for pid in descendants.values())
    finally:
        # A failing cleanup regression must not leave the fixture's sleepers behind.
        for pid in descendants.values():
            identity = _process_identity(pid)
            if identity and identity[1] == starts.get(pid) and identity[2] != "Z":
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
