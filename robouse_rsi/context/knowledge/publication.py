"""Manage knowledge publication across trials using explicit content providers."""

from pathlib import Path

from robouse_rsi.context.knowledge.providers import KNOWLEDGE_PROVIDERS
from robouse_rsi.core.knowledge import KnowledgeProvider
from robouse_rsi.utils.io.json import atomic_json


class CampaignKnowledge:
    def __init__(self, directory, definitions, *, providers=None):
        self.directory = Path(directory)
        self.definitions = definitions
        self.snapshots = {}
        factories = {**KNOWLEDGE_PROVIDERS, **(providers or {})}
        unknown = set(definitions.values()) - factories.keys()
        if unknown:
            raise ValueError(f"Unknown campaign knowledge protocols: {sorted(unknown)}")
        self.providers: dict[str, KnowledgeProvider] = {
            name: factories[protocol](self.root(name)) for name, protocol in definitions.items()
        }

    def root(self, name):
        return self.directory / name

    def bind(self, config, executor, binding, trial):
        name = binding["name"]
        self.providers[name].bind(
            config, executor, binding["access"], trial, self.snapshots.get(name)
        )
        return config

    def freeze(self, name):
        if name in self.snapshots:
            raise ValueError("Knowledge already frozen")
        snapshot = self.providers[name].freeze()
        self.snapshots[name] = snapshot
        protocol = self.definitions[name]
        atomic_json(self.root(name) / "snapshot.json", {"protocol": protocol, **snapshot})
        return {"name": name, "protocol": protocol, **snapshot}

    def verify(self, name):
        self.providers[name].verify(self.snapshots[name])
