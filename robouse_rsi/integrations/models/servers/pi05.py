from __future__ import annotations

import json
import logging
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from robouse_rsi.integrations.models.pi05 import PI05Backend
from robouse_rsi.integrations.transport.inference.protocol import MEDIA_TYPE, InferenceRequest

LOGGER = logging.getLogger("pi05_rpc")
MAX_BODY_BYTES = 16 * 1024 * 1024


class PolicyService:
    def __init__(self, backend: PI05Backend) -> None:
        self.backend = backend

    def health(self) -> dict:
        return self.backend.health()

    def infer(self, payload: bytes) -> bytes:
        request = InferenceRequest.from_bytes(payload)
        response = self.backend.infer(request)
        return response.to_bytes()


def create_http_server(host: str, port: int, service: PolicyService) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self) -> None:  # noqa: N802
            if self.path != "/health":
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})
                return
            self._send_json(HTTPStatus.OK, service.health())

        def do_POST(self) -> None:  # noqa: N802
            if self.path != "/v1/infer":
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})
                return
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_BODY_BYTES:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid content length"})
                return
            body = self.rfile.read(length)
            try:
                response = service.infer(body)
            except Exception as exc:  # report, never crash the server on one bad request
                LOGGER.exception("inference failed")
                self._send_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"{type(exc).__name__}: {exc}"}
                )
                return
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", MEDIA_TYPE)
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

        def _send_json(self, status: HTTPStatus, body: dict) -> None:
            data = json.dumps(body, sort_keys=True).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, fmt: str, *args: object) -> None:
            LOGGER.debug(fmt, *args)

    return ThreadingHTTPServer((host, port), Handler)


def serve(backend, *, host, port):
    """Serve an injected backend; caller retains backend ownership."""
    server = create_http_server(host, port, PolicyService(backend))
    try:
        LOGGER.info("pi05 policy server listening on http://%s:%s", host, port)
        server.serve_forever()
    finally:
        server.server_close()
