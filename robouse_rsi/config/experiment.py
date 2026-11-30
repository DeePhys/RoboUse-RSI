"""Human experiment identity, independent of runtime IDs and storage paths."""

import re


def validate_experiment(value):
    if not isinstance(value, dict) or set(value) - {
        "name",
        "benchmark",
        "task",
        "method",
        "variant",
        "seed",
    }:
        raise ValueError("experiment accepts name, benchmark, task, method, variant and seed")
    for key, item in value.items():
        if key == "seed":
            if type(item) is not int or item < 0:
                raise ValueError("experiment.seed must be a nonnegative integer")
        elif not isinstance(item, str) or not item.strip():
            raise ValueError(f"experiment.{key} must be a nonempty string")
    if "name" in value and not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,119}", value["name"]):
        raise ValueError("experiment.name must use lowercase letters, digits, _ or - (max 120)")
    return value


def _slug(value):
    return re.sub(r"[^a-z0-9_-]+", "-", str(value).lower()).strip("-_") or "unknown"


def experiment_identity(config=None):
    config = config if isinstance(config, dict) else {}
    run = config.get("run", config)
    run = run if isinstance(run, dict) else config
    spec = {**run.get("experiment", {}), **config.get("experiment", {})}
    validate_experiment(spec)
    bindings = run.get("bindings", {})
    binding = bindings.get(run.get("environment_role", "environment"), {})
    service = run.get("services", {}).get(binding.get("service", "environment"), {})
    settings = service.get("settings", {})
    native = settings.get("settings", {})
    benchmark = run.get("benchmark", settings.get("name", "custom"))
    if isinstance(benchmark, dict):
        benchmark = benchmark.get("name", "custom")
    method = (
        config.get("method")
        or run.get("method")
        or ("tool-policy" if run.get("policies") else "agent")
    )
    if isinstance(method, dict):
        method = method.get("name", "agent")
    method = {"window_supervision": "supervised-policy"}.get(method, method)
    if method == "agent":
        method = "tool-policy" if run.get("policies") else "direct"
    seed = run.get("seed", native.get("seed"))
    # Do not silently label an unknown/multi-seed experiment as seed zero.
    if type(seed) is not int or seed < 0:
        seed = None
    identity = {
        "benchmark": _slug(spec.get("benchmark", benchmark)),
        "task": _slug(
            spec.get(
                "task",
                run.get(
                    "task",
                    run.get("task_name", native.get("task", native.get("task_name", "task"))),
                ),
            )
        ),
        "method": _slug(spec.get("method", method)),
        "variant": _slug(spec["variant"]) if spec.get("variant") else None,
        "seed": spec.get("seed", seed),
    }
    identity["name"] = spec.get("name") or "-".join(
        identity[k] for k in ("benchmark", "task", "method", "variant") if identity[k]
    )
    if len(identity["name"]) > 120:
        raise ValueError("Generated experiment name exceeds 120 characters; set experiment.name")
    return identity
