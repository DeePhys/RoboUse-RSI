"""Small standard-library JSON RPC client; library failures raise exceptions."""

import base64
import json
import struct
import urllib.error
import urllib.request

DEFAULT_ENDPOINT = "http://127.0.0.1:8420"


class JsonRpcError(RuntimeError):
    pass


_FMT = {
    "float64": ("d", 8),
    "float32": ("f", 4),
    "int64": ("q", 8),
    "int32": ("i", 4),
    "int16": ("h", 2),
    "int8": ("b", 1),
    "uint64": ("Q", 8),
    "uint32": ("I", 4),
    "uint16": ("H", 2),
    "uint8": ("B", 1),
    "bool": ("?", 1),
}


def _decode(obj):
    """Turn the server's ndarray markers back into nested lists."""
    if isinstance(obj, dict):
        if "__ndarray__" in obj and set(obj) <= {"__ndarray__", "dtype", "shape"}:
            raw = base64.b64decode(obj["__ndarray__"])
            dtype = str(obj.get("dtype"))
            shape = list(obj.get("shape") or [])
            if dtype not in _FMT:
                return {"_unsupported_dtype": dtype, "shape": shape}
            fmt, size = _FMT[dtype]
            flat = list(struct.unpack(f"<{len(raw) // size}{fmt}", raw))
            for dim in reversed(shape[1:]):
                flat = [flat[i : i + dim] for i in range(0, len(flat), dim)]
            return flat
        if "__npscalar__" in obj and set(obj) <= {"__npscalar__", "dtype"}:
            return obj["__npscalar__"]
        return {k: _decode(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_decode(v) for v in obj]
    return obj


def call(endpoint: str, method: str, timeout: float = 1800.0, **kwargs):
    body = json.dumps({"method": method, "args": [], "kwargs": kwargs}).encode()
    req = urllib.request.Request(
        endpoint.rstrip("/") + "/call",
        data=body,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode())
    except urllib.error.URLError as exc:
        raise JsonRpcError(f"cannot reach {endpoint}: {exc}") from exc
    if isinstance(payload, dict) and payload.get("error"):
        raise JsonRpcError(str(payload["error"]).strip().splitlines()[-1])
    result = payload.get("result") if isinstance(payload, dict) else payload
    return _decode(result)


class JsonRpcService:
    def __init__(self, endpoint, timeout):
        self.endpoint, self.timeout = endpoint, timeout

    def call(self, payload, *, operation):
        return call(self.endpoint, operation, timeout=self.timeout, **payload)
