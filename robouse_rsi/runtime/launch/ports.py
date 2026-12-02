"""Wait for a bind address; never discover or terminate its existing owner."""

import math
import socket
import time


def wait_for_port(host: str, port: int, timeout: float = 45.0):
    if not math.isfinite(timeout) or timeout < 0:
        raise ValueError("Port wait must be finite and nonnegative")
    if not 1 <= port <= 65535:
        raise ValueError("Port must be between 1 and 65535")
    deadline = time.monotonic() + timeout
    while True:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                probe.bind((host, port))
            return
        except OSError as exc:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(
                    f"Port {host}:{port} is occupied; its owner was left running"
                ) from exc
            time.sleep(min(0.2, remaining))
