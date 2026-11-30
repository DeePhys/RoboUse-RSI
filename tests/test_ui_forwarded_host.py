"""Read-only SSH forwarding may use a different browser-side loopback port."""

import json
import threading
from http.client import HTTPConnection

import pytest

from openrsi.ui.server import DashboardServer, _is_loopback_host


@pytest.mark.parametrize(
    "host",
    [
        "localhost",
        "localhost:18872",
        "LOCALHOST:80",
        "127.0.0.1",
        "127.0.0.1:65535",
        "[::1]",
        "[::1]:18872",
    ],
)
def test_loopback_authority_accepts_only_literal_local_hosts(host):
    assert _is_loopback_host(host)


@pytest.mark.parametrize(
    "host",
    [
        None,
        "",
        "attacker.invalid:18872",
        "localhost.attacker.invalid:18872",
        "localhost.:18872",
        "127.0.0.1.attacker.invalid",
        "192.168.1.10:18872",
        "0.0.0.0:18872",
        "127.1:18872",
        "2130706433:18872",
        "::1",
        "[::ffff:127.0.0.1]:18872",
        "user@localhost:18872",
        "localhost:18872@attacker.invalid",
        "localhost:18872/path",
        "localhost:18872?query",
        "localhost:18872#fragment",
        "http://localhost:18872",
        "localhost:",
        "localhost:0",
        "localhost:65536",
        "localhost:-1",
        "localhost:+80",
        "localhost:1.0",
        "localhost:１２３",
        "localhost:80:90",
        "localhost:80,attacker.invalid",
        " localhost:80",
        "localhost:80 ",
        "localhost:80\t",
        "localhost:80\n",
    ],
)
def test_loopback_authority_rejects_ambiguous_or_external_hosts(host):
    assert not _is_loopback_host(host)


@pytest.fixture(scope="module")
def dashboard(tmp_path_factory):
    with DashboardServer(tmp_path_factory.mktemp("forwarded-ui"), port=0) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        yield server
        server.shutdown()
        thread.join(timeout=5)


def request(server, path, host, *, method="GET", origin=None):
    connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    headers = {"Host": host}
    if origin is not None:
        headers.update({"Origin": origin, "Content-Type": "application/json"})
    connection.request(
        method, path, body='{"id":"probe"}' if method == "POST" else None, headers=headers
    )
    response = connection.getresponse()
    result = response.status, dict(response.getheaders()), response.read()
    connection.close()
    return result


@pytest.mark.parametrize("hostname", ["localhost", "127.0.0.1", "[::1]"])
def test_forwarded_loopback_port_reads_ui_assets_and_api(dashboard, hostname):
    port = 18872 if dashboard.server_port != 18872 else 18873
    host = f"{hostname}:{port}"
    for path in ("/ui4/", "/ui4/role-content.js", "/api/runs"):
        status, headers, body = request(dashboard, path, host)
        assert status == 200 and body
        assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert isinstance(json.loads(request(dashboard, "/api/runs", host)[2])["runs"], list)
    assert dashboard.server_address[0] == "127.0.0.1"


@pytest.mark.parametrize(
    "host",
    [
        "attacker.invalid:18872",
        "localhost.attacker.invalid:18872",
        "192.168.1.10:18872",
        "user@localhost:18872",
        "localhost:18872/path",
        "localhost:18872?query",
        "localhost:18872#fragment",
        "localhost:65536",
        "localhost:0",
    ],
)
def test_get_still_rejects_external_and_malformed_authorities(dashboard, host):
    assert request(dashboard, "/api/runs", host)[0] == 403


def test_get_rejects_duplicate_host_headers(dashboard):
    connection = HTTPConnection("127.0.0.1", dashboard.server_port, timeout=5)
    connection.putrequest("GET", "/api/runs", skip_host=True)
    connection.putheader("Host", "localhost:18872")
    connection.putheader("Host", "attacker.invalid:18872")
    connection.endheaders()
    response = connection.getresponse()
    assert response.status == 403
    response.read()
    connection.close()


def test_forwarded_host_does_not_relax_post_launch_protection(dashboard):
    port = 18872 if dashboard.server_port != 18872 else 18873
    host = f"localhost:{port}"
    origin = f"http://{host}"
    assert (
        request(dashboard, "/api/experiments/start", host, method="POST", origin=origin)[0] == 405
    )

    class NeverLaunch:
        def start(self, _):
            raise AssertionError("Forwarded host must not authorize experiment launch")

    dashboard.launcher = NeverLaunch()
    try:
        assert (
            request(dashboard, "/api/experiments/start", host, method="POST", origin=origin)[0]
            == 403
        )
    finally:
        dashboard.launcher = None
