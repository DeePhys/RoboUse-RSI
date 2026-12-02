"""Construct native environments only when a benchmark is selected."""

import sys

from robouse_rsi.config.benchmarks import BENCHMARKS as CATALOG
from robouse_rsi.config.benchmarks import definition
from robouse_rsi.config.paths import benchmark_root
from robouse_rsi.integrations.benchmarks.protocol import BenchmarkSession
from robouse_rsi.utils.plugins import load_factory

BENCHMARKS = tuple(CATALOG)


def configure_imports(name):
    root = benchmark_root(name)
    paths = [str(root / directory) for directory in definition(name).import_paths]
    if paths:
        if not root.is_dir():
            raise FileNotFoundError(root)
        sys.path[:] = paths + [p for p in sys.path if p not in paths]
    return root


def create_environment(name, *, settings=None, **kwargs):
    spec = definition(name)
    configure_imports(name)
    return load_factory(spec.environment)(**{**dict(settings or {}), **kwargs})


def load_benchmark(name, *, settings=None, codec=None, **kwargs):
    spec = definition(name)
    if codec is None:
        codec = load_factory(spec.codec)(**spec.codec_options)
    tools = load_factory(spec.tools) if spec.tools else None
    env = create_environment(name, settings=settings, **kwargs)
    try:
        return BenchmarkSession(name, env, codec, tools=tools(env, codec) if tools else None)
    except BaseException:
        env.close()
        raise
