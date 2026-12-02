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
    experiment_settings = {**run.get("experiment", {}), **config.get("experiment", {})}
    validate_experiment(experiment_settings)
    bindings = run.get("bindings", {})
    environment_binding = bindings.get(run.get("environment_role", "environment"), {})
    environment_service = run.get("services", {}).get(
        environment_binding.get("service", "environment"), {}
    )
    service_settings = environment_service.get("settings", {})
    environment_settings = service_settings.get("settings", {})
    benchmark = run.get("benchmark", service_settings.get("name", "custom"))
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
    seed = run.get("seed", environment_settings.get("seed"))
    # Do not silently label an unknown/multi-seed experiment as seed zero.
    if type(seed) is not int or seed < 0:
        seed = None
    environment_task = environment_settings.get(
        "task",
        environment_settings.get("task_name", "task"),
    )
    run_task = run.get("task", run.get("task_name", environment_task))
    variant = experiment_settings.get("variant")
    identity = {
        "benchmark": _slug(experiment_settings.get("benchmark", benchmark)),
        "task": _slug(experiment_settings.get("task", run_task)),
        "method": _slug(experiment_settings.get("method", method)),
        "variant": _slug(variant) if variant else None,
        "seed": experiment_settings.get("seed", seed),
    }
    identity["name"] = experiment_settings.get("name") or "-".join(
        identity[k] for k in ("benchmark", "task", "method", "variant") if identity[k]
    )
    if len(identity["name"]) > 120:
        raise ValueError("Generated experiment name exceeds 120 characters; set experiment.name")
    return identity
