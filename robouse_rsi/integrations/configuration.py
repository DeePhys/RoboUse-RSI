from urllib.parse import urlsplit


def settings(spec, allowed, required=()):
    values = dict(spec.settings)
    if set(values) - set(allowed):
        raise ValueError(f"{spec.adapter}: unknown settings {sorted(set(values) - set(allowed))}")
    for key in required:
        if not values.get(key):
            raise ValueError(f"{spec.adapter}: {key} is required")
    return values


def endpoint(value):
    parsed = urlsplit(value)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        raise ValueError("endpoint must be an HTTP(S) URL without embedded credentials")
    return value.rstrip("/")
