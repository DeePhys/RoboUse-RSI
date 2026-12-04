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
