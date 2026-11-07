"""Resolve declared local resource paths before a simulator changes its cwd."""

from copy import deepcopy
from pathlib import Path


def resolve_agent_paths(config, base):
    config = deepcopy(config)
    run = config.get("run", config)
    base = Path(base).expanduser().resolve()

    def resolve(mapping, names):
        for name in names:
            if mapping.get(name):
                value = Path(mapping[name]).expanduser()
                mapping[name] = str(value if value.is_absolute() else base / value)

    resolve(run.get("experience", {}), ("root",))
    resolve(run.get("code_session", {}), ("knowledge_root", "frozen_root", "context_file"))
    resolve(run.get("recording", {}), ("dataset_root",))
    for key in ("emerge", "verification"):
        resolve(run.get(key, {}), ("workspace",))
    for definition in run.get("services", {}).values():
        settings = definition.get("settings", {})
        if definition.get("adapter") == "local_policy":
            resolve(settings, ("python", "log"))
            resolve(settings.get("model_settings", {}), ("weights", "tokenizer"))
        elif definition.get("adapter") == "file_relay":
            resolve(settings, ("directory",))
        elif definition.get("adapter") == "native_session":
            resolve(settings, ("python",))
        elif definition.get("adapter") == "local_adapter":
            resolve(settings, ("python", "log"))
            resolve(settings.get("settings", {}), ("checkpoint",))
        elif definition.get("adapter") in {"sam3", "sam3_transformers"}:
            resolve(settings, ("checkpoint",))
        elif definition.get("adapter") == "local_pi05":
            resolve(settings, ("python", "weights", "log"))
    return config
