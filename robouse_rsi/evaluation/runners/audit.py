"""Run an explicitly requested post-hoc model review without simulator execution."""

import json
from pathlib import Path

from robouse_rsi.config.services import parse_services
from robouse_rsi.context.assembly.posthoc import audit_payload
from robouse_rsi.runtime.services import (
    RoleBinding,
    ServiceRuntime,
    ServiceSpec,
    builtin_registry,
)
from robouse_rsi.runtime.services.generation import generate_structured


def audit(batch, *, model="gpt-6-astra", reviewer_config=None, reviewer=None):
    """Keep review artifacts separate from benchmark scores and online judgments.

    An injected StructuredAgent shares the caller's service lifecycle. Otherwise
    use the configured judge binding, or the existing Codex default.
    """
    root = Path(batch).resolve()
    evidence = root / "trajectory/supervision/observations"
    observations = [json.loads(p.read_text()) for p in sorted(evidence.glob("*.json"))]
    unified = (
        root if (root / "manifest.json").exists() else root / "trajectory/supervision"
    )
    if (unified / "manifest.json").exists():
        from robouse_rsi.evaluation.records.experiments import events

        observations = [
            r["data"]["metadata"]
            for r in events(unified, category="benchmark", resolve=True)
            if r["event"] == "observation.presented"
        ]
    if not observations:
        raise ValueError(f"No saved supervision observations in {evidence}")
    payload = audit_payload(observations)
    directory = root / "posthoc-judge"

    def review(call):
        directory.mkdir(exist_ok=True)
        result = call(payload, directory=str(directory), timeout=360)
        (directory / "output.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n"
        )
        return result

    if reviewer is not None:
        return review(
            lambda payload, **options: reviewer.decide(payload, **options).result
        )
    if reviewer_config is None:
        definitions = {"review": ServiceSpec("codex_structured", {"model": model})}
        bindings = {"judge": RoleBinding("review", ("generate",), {"effort": "xhigh"})}
    else:
        config = json.loads(Path(reviewer_config).read_text())
        definitions, bindings = parse_services(config["services"], config["bindings"])
        if "judge" not in bindings or "generate" not in bindings["judge"].operations:
            raise ValueError(
                "Post-hoc review requires a judge binding supporting generate"
            )
    with ServiceRuntime(definitions, bindings, builtin_registry()) as services:
        return review(
            lambda payload, **options: generate_structured(
                services.role("judge"), payload, **options
            )
        )
