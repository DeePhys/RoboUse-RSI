"""Annotate prepared examples through an injected model service."""

import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from robouse_rsi.config.memory import defaults, fewshot_root
from robouse_rsi.context.assembly.annotation import annotation_prompt
from robouse_rsi.context.memory.ingestion.annotations import prepare_annotation
from robouse_rsi.integrations.providers.judge_contracts import SessionInput
from robouse_rsi.runtime.services import RoleBinding, ServiceRuntime, ServiceSpec, builtin_registry


def annotate(bank, family, service, *, redo=False):
    bank = Path(bank).resolve()
    results = []
    for folder in sorted((bank / family).glob("*/*")):
        if not folder.is_dir() or ((folder / "notes.json").exists() and not redo):
            continue
        try:
            body = (folder / "exemplar.txt").read_text(encoding="utf-8")
            kind = json.loads((folder / "raw.json").read_text()).get("kind", "repair")
            body = re.sub(
                r"\[\[IMAGE:(?!/)([^\]]+)\]\]", lambda m: f"[[IMAGE:{bank / m.group(1)}]]", body
            )
            with TemporaryDirectory(prefix="robouse-rsi-annotation-") as temporary:
                response = service.call(
                    SessionInput(annotation_prompt(body, kind=kind)),
                    operation="generate",
                    output=str(Path(temporary) / "response.json"),
                )
            notes = prepare_annotation(response["result"], kind=kind)
            (folder / "notes.json").write_text(
                json.dumps(notes, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            results.append(
                {"path": str(folder), "status": "rejected" if notes["auto_reject"] else "pending"}
            )
        except Exception as exc:
            results.append({"path": str(folder), "status": "error", "error": str(exc)})
    return results


def run_from_options(options):
    model = options.model if options.engine == "api" or options.model != "gpt-6-astra" else "qwen38"
    settings = {**defaults()["annotation"], "engine": options.engine, "model": model}
    with ServiceRuntime(
        {"model": ServiceSpec("judge", settings)},
        {"annotator": RoleBinding("model", ("generate",))},
        builtin_registry(),
    ) as services:
        return annotate(
            fewshot_root(os.environ), options.family, services.role("annotator"), redo=options.redo
        )
