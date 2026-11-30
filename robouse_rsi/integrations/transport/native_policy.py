"""Private inherited socket transport; no policy service port or pickle loading."""

import json
import struct

from robouse_rsi.integrations.transport.http_rpc import _from_json, _NumpyEncoder

MAX_MESSAGE = 32 * 1024 * 1024


def send(sock, value):
    body = json.dumps(value, cls=_NumpyEncoder, allow_nan=False).encode()
    if len(body) > MAX_MESSAGE:
        raise ValueError("PyRUA-Lean message exceeds limit")
    sock.sendall(struct.pack("!I", len(body)) + body)


def _read(sock, length):
    chunks = bytearray()
    while len(chunks) < length:
        data = sock.recv(length - len(chunks))
        if not data:
            raise EOFError("PyRUA-Lean policy connection closed")
        chunks.extend(data)
    return chunks


def receive(sock):
    size = struct.unpack("!I", _read(sock, 4))[0]
    if size > MAX_MESSAGE:
        raise ValueError("PyRUA-Lean message exceeds limit")
    return _from_json(json.loads(_read(sock, size)))
