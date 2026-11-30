"""RoboTwin 2.0 pi0.5 policy inference server (openpi websocket protocol).

Wraps RoboTwin's official adapter ``policy/pi05/deploy_policy.py`` / ``pi_model.py::PI0``
so that each request reproduces ``deploy_policy.eval`` semantics exactly:

    reset=True  -> deploy_policy.reset_model(model); model.set_language(instruction)
    every call  -> model.update_observation_window(input_rgb_arr, input_state)
                   actions = model.get_action()[:model.pi0_step]

Request (msgpack-numpy via openpi_client.WebsocketClientPolicy.infer):
    {"input_rgb_arr": [head, right, left] uint8 HxWx3  (= deploy_policy.encode_obs()[0]),
     "input_state": float32[14]                         (= deploy_policy.encode_obs()[1]),
     "instruction": str, "reset": bool}
Response: {"actions": float32[H,14], "infer_ms": float, "n_calls": int} (+ server_timing added by
WebsocketPolicyServer).

Must be started with cwd = RoboTwin root (pi_model.py uses relative checkpoint paths) and with
PYTHONPATH containing policy/pi05/src, policy/pi05/packages/openpi-client/src and the RoboTwin root.
See ops/podlib/policy_replica.sh (family ``robotwin``).

Train-config reconciliation
---------------------------
The checkpoint's ``metadata.pt`` stores the config it was actually trained with. The registered
openpi config ``pi05_robotwin_clean_multitask`` was reconstructed by hand and (as of 2026-09-19)
disagrees with metadata on ``action_horizon`` (32 vs 50) and ``adapt_to_pi`` (True vs False).
By default (``--config-source metadata``) this server overrides those fields from metadata.pt by
wrapping ``openpi.training.config.get_config`` before PI0 is built — PI0 itself is untouched.
``--config-source registered`` uses the registered config verbatim.
"""

from __future__ import annotations

import logging

log = logging.getLogger("robotwin_policy_server")


def serve(policy, *, host, port, metadata):
    """Expose a loaded policy over the vendor websocket protocol."""
    from openpi.serving import websocket_policy_server

    server = websocket_policy_server.WebsocketPolicyServer(
        policy,
        host=host,
        port=port,
        metadata=metadata,
    )
    log.info("serving on %s:%d", host, port)
    server.serve_forever()
