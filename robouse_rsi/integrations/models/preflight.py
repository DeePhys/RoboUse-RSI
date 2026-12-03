from pathlib import Path

from robouse_rsi.config.integrations.policies import definition
from robouse_rsi.config.paths import benchmark_root


def preflight_model(name, settings):
    entry = definition(name)
    if entry.kind == "workflow":
        return
    if name == "openwam" and str(settings.get("allow_dummy_policy", False)).lower() in {
        "true",
        "1",
        "yes",
    }:
        return
    if name == "robotwin_pi05":
        base = Path(settings.get("root") or benchmark_root("robotwin")).expanduser()
        required = [base / "policy/pi05/deploy_policy.py"]
        checkpoint = (
            base
            / "policy/pi0/checkpoints"
            / settings.get("train_config", "pi05_robotwin_clean_multitask")
            / settings.get("model_name", "crelf_democlean")
            / str(settings.get("checkpoint_id", "35000"))
        )
        if not checkpoint.is_dir():
            raise FileNotFoundError(checkpoint)
        if settings.get("config_source", "metadata") == "metadata":
            required.append(checkpoint / "metadata.pt")
    else:
        if not settings.get("weights"):
            raise ValueError(f"{name} requires a local weights directory")
        checkpoint = Path(settings["weights"]).expanduser()
        if not checkpoint.is_dir():
            raise FileNotFoundError(checkpoint)
        required = []
        if name in {"pi05_rlinf", "pi05_libero_rlinf"}:
            required.append(checkpoint / "model.safetensors")
        elif name in {"pi05_flash", "pi05"}:
            required += [checkpoint / "model.safetensors", checkpoint / "config.json"]
        elif name == "openwam":
            required.append(checkpoint / "config.yaml")
        if name == "pi05_flash":
            if not settings.get("tokenizer"):
                raise ValueError("pi05_flash requires a local tokenizer directory")
            required.append(Path(settings["tokenizer"]).expanduser() / "tokenizer.json")
        elif name in {"pi05_rlinf", "pi05_libero_rlinf"} and settings.get("tokenizer"):
            required.append(Path(settings["tokenizer"]).expanduser())
    for path in required:
        if not path.is_file():
            raise FileNotFoundError(path)
