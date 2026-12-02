"""Expose one isolated RoboScope episode to an existing HTTP policy client."""

import signal
import threading

from robouse_rsi.integrations.roboscope.service import RoboScopePolicyModel
from robouse_rsi.integrations.transport.http_rpc import HttpRpcServer
from robouse_rsi.integrations.transport.policy import dispatch_for


def serve_bridge(socket_path, port, *, seed=0, task="robouse_rsi", timeout=900):
    model = RoboScopePolicyModel(socket_path, seed=seed, task=task, timeout=timeout)
    if model.health().get("state") != "ready":
        raise RuntimeError("RoboScope policy has not finished loading")
    server = HttpRpcServer(("127.0.0.1", port), dispatch_for(model))

    def stop(_signum, _frame):
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        server.serve_forever()
    finally:
        server.server_close()
        model.close()
