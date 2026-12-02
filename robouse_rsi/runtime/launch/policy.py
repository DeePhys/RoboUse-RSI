"""Assemble a configured native model or ICL workflow and expose policy RPC."""

import json

from robouse_rsi.config.documents import load_mapping
from robouse_rsi.config.policies import definition
from robouse_rsi.integrations.models.loading import load_model
from robouse_rsi.integrations.transport.policy import serve


def load_policy(name, settings=None, *, benchmark=None, factory=None):
    entry = definition(name)
    if benchmark is not None and benchmark not in entry.benchmarks:
        raise ValueError(f"Policy {name} supports {entry.benchmarks}, not {benchmark!r}")
    if entry.kind == "model":
        if factory is not None:
            raise ValueError("Model deployments use their model adapter, not a policy factory")
        return load_model(name, settings, benchmark=benchmark)
    from robouse_rsi.utils.plugins import load_factory

    return load_factory(factory or entry.factory)(dict(settings or {}))


def run_from_options(args):
    config = load_mapping(args.config)
    if set(config) - {"model", "benchmark", "settings", "host", "port", "factory"}:
        raise ValueError("Unknown policy deployment settings")
    entry = definition(config["model"])
    benchmark = config.get("benchmark")
    if benchmark and benchmark not in entry.benchmarks:
        raise ValueError("Model and benchmark are incompatible")
    if args.dry_run:
        print(
            json.dumps(
                {
                    "model": config["model"],
                    "benchmark": benchmark,
                    "observation_format": entry.observation_format,
                    "action_format": entry.action_format,
                },
                indent=2,
            )
        )
        return 0
    serve(
        load_policy(
            config["model"],
            config.get("settings"),
            benchmark=benchmark,
            factory=config.get("factory"),
        ),
        host=config.get("host", "127.0.0.1"),
        port=int(config.get("port", 19000)),
    )
    return 0


def run_icl_from_options(args):
    agent = load_policy(
        "icl",
        {
            "model": args.model,
            "task_name": args.task,
            "seed": args.seed,
            "reasoning_effort": args.reasoning_effort,
            "provider": args.provider,
            "memory_strategy": args.memory_strategy,
        },
        factory=getattr(args, "policy_factory", None),
    )
    serve(agent, host=args.host, port=args.port)
    return 0
