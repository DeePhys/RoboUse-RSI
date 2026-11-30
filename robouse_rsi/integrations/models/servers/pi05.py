"""HTTP inference server for the pi0.5 (LeRobot PI05Policy) checkpoint,
speaking the SAME wire protocol (robot/protocol.py InferenceRequest/
InferenceResponse over POST /v1/infer, GET /health) as the official
Cosmos rpc/server.py -- so the existing robot/client.py CosmosPolicyClient
and all downstream runners work against this server unmodified.

pi0.5-specific alignment (verified against the actual checkpoint on
2026-09-07/08):
  - Loaded via LeRobot's own `get_policy_class("pi05").from_pretrained`
    + `make_pre_post_processors(pretrained_path=...)` -- normalization
    stats (QUANTILES) load from the checkpoint's own safetensors, not
    re-derived here.
  - REQUIRES lerobot>=0.6.x (git main, NOT the PyPI 0.4.4 release, which
    ships a broken pi05 that gates on a transformers_replace patch that
    doesn't exist anywhere) and Python>=3.12 (lerobot main's own
    requirement). Run this file with the dedicated
    `.venvs/pi05_py312/bin/python` interpreter, never $COSMOS_POLICY_ENV.
  - Checkpoint's own config: observation.state shape (16,). CONFIRMED
    2026-09-08 against the actual training data conversion script
    (`robocasa-benchmark/openpi`'s `examples/robocasa/
    convert_robocasa_to_lerobot.py`): state = concat([
    robot0_base_to_eef_pos(3), robot0_base_to_eef_quat(4),
    robot0_base_pos(3), robot0_base_quat(4), robot0_gripper_qpos(2)])
    -- i.e. `proprio_base_rel`(7) + `proprio_ext`(7) + `proprio[0:2]`
    (gripper only) in THIS project's protocol terms. An earlier guess
    (plain `proprio`(9) + `proprio_ext`(7), absolute EEF pose first,
    gripper first) was WRONG -- confirmed by the first 24x5 coarse gate
    (18.3% overall, but every single precision pick-and-place task
    scored exactly 0/5 while push/turn/open/close tasks partially
    succeeded, the exact signature of a garbled EEF-position input).
  - 3 cameras at 128x128 (checkpoint's own input_features), keyed by
    LeRobot's `observation.images.robot0_agentview_left_image` /
    `..._right_image` / `..._eye_in_hand_image` -- mapped 1:1 from this
    project's primary/secondary/wrist camera convention (same mapping
    Cosmos's own prepare_observation uses), resized down from the
    protocol's 224x224 to 128x128 (area-interpolation, since we are
    downsizing).
  - Native execution horizon: n_action_steps=25 out of chunk_size=50
    (confirmed from the loaded config -- supersedes any looser "32"
    assumption). This server returns the FULL 50-step chunk in
    `future_images`-free InferenceResponse.actions (shape (K, 50, 12));
    the CALLER (a new eval runner, not yet written) is responsible for
    executing only the first `n_action_steps` and requesting fresh
    candidates for the next chunk, per the coarse-gate protocol's own
    "predict 50, execute 25" rule -- this server does not know or enforce that
    truncation itself, matching how the Cosmos backend also lets the
    caller decide execution length.
  - values are all 0.0 (no value head); no future_images ever returned
    (return_future_images is accepted but ignored, matching the
    documented plan -- pi0.5 does not imagine future frames).
  - One seed -> one candidate; K = num_queries independent forward
    passes, each with `torch.manual_seed(seed_i)` before sampling (the
    model's own sampling noise is seeded, matching the protocol's
    seeds contract as closely as a diffusion/flow action head allows).

Run:
    CUDA_VISIBLE_DEVICES=0 <pi05-venv>/bin/python \
        -m robouse_rsi.cli.main serve pi05 \
        --host 0.0.0.0 --port 8900 \
        --checkpoint <checkpoints>/pi05-robocasa-H50

  Run it from the repository root (the module lives in rpc/). The venv is the
  Python 3.12 one with lerobot installed; see environment/README.md.
"""

from __future__ import annotations

import json
import logging
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from robouse_rsi.integrations.models.pi05 import PI05Backend
from robouse_rsi.integrations.transport.inference.protocol import MEDIA_TYPE

LOGGER = logging.getLogger("pi05_rpc")
MAX_BODY_BYTES = 16 * 1024 * 1024


class PolicyService:
    def __init__(self, backend: PI05Backend) -> None:
        self.backend = backend

    def health(self) -> dict:
        return self.backend.health()

    def infer(self, payload: bytes) -> bytes:
        from robouse_rsi.integrations.transport.inference.protocol import InferenceRequest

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
            # robot/client.py's CosmosPolicyClient strictly checks the
            # response Content-Type equals MEDIA_TYPE (not the generic
            # generic application/octet-stream used by other services --
            # this server must speak to the
            # existing CosmosPolicyClient unmodified).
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
