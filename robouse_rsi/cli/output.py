import json


def emit(obj) -> None:
    print(json.dumps(obj, separators=(",", ":"), default=str))
