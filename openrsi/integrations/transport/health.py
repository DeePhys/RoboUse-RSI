"""Bounded HTTP readiness checks, without process ownership or launch policy."""

from urllib.error import URLError
from urllib.request import urlopen


def http_ready(url: str, timeout: float = 5.0) -> bool:
    try:
        with urlopen(url, timeout=timeout) as response:
            return 200 <= response.status < 300
    except (OSError, URLError):
        return False


def chat_replicas(settings):
    return {
        port: "ok" if http_ready(f"http://{settings.host}:{port}/v1/models") else "down"
        for port in settings.ports
    }
