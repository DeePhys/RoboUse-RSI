"""Install the site's directory tree and runtime manifests under one shared data root."""

from pathlib import Path

from setuptools import setup

files = [
    *Path("website/static").rglob("*"),
    *Path("assets/manifests").glob("*.json"),
    Path("environment/benchmarks/benchmark-runtimes.json"),
    Path("environment/sources/benchmark-dependencies.json"),
]
directories = {}
for path in sorted(files):
    if path.is_file():
        destination = Path("share/robouse-rsi") / path.parent
        directories.setdefault(str(destination), []).append(str(path))

setup(data_files=list(directories.items()))
