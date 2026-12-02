"""Read-only resource checks for the policy-led supervision workflow."""

import json
from pathlib import Path

from robouse_rsi.config.runtime import Settings

REQUIRED_FILES = (
    "robouse_rsi/cli/scripts/run.sh",
    "robouse_rsi/runtime/launch/supervision.sh",
    "robouse_rsi/runtime/launch/environment.sh",
    "robouse_rsi/runtime/launch/children.sh",
    "robouse_rsi/cli/commands/serve.py",
    "robouse_rsi/runtime/launch/supervision_lane.sh",
    "robouse_rsi/cli/commands/tools.py",
    "robouse_rsi/cli/commands/memory.py",
    "robouse_rsi/cli/scripts/service.sh",
    "robouse_rsi/config/prompts/JUDGE_BRIEF_V7.md",
    "robouse_rsi/config/prompts/BRIEF_PNP.md",
    "robouse_rsi/config/prompts/BRIEF_MECH.md",
)


def preflight(settings: Settings, environment: dict[str, str]) -> dict:
    """Check inputs without sourcing shell files, querying APIs or loading a GPU."""
    settings.validate()
    root = Path(settings.repo_root)
    required = list(REQUIRED_FILES)
    if settings.family == "robotwin":
        required.append("robouse_rsi/config/prompts/BRIEF_RT.md")
    if environment.get("SCREEN", "1") == "1":
        required.append("robouse_rsi/cli/commands/supervision.py")
    checks = [
        {"path": str(root / required_path), "ok": (root / required_path).is_file()}
        for required_path in required
    ]
    if environment.get("SCREEN", "1") == "1":
        screener = (
            Path(environment.get("SCREENER_DIR") or root / "robouse_rsi/evaluation/detection")
            / "screener.py"
        )
        checks.append({"path": str(screener), "ok": screener.is_file()})
    bank = root / "data/memory/robocasa"
    if settings.family == "robotwin":
        label = environment.get("RT_MEMORY_BANK", "robotwin_noreset")
        if label in (
            "robotwin",
            "robotwin_noreset",
            "memory_bank_robotwin",
            "memory_bank_robotwin_noreset",
        ):
            bank = root / "data/memory/robotwin_noreset"
        elif "/" in label:
            bank = root / label
        else:
            bank = root / "data/memory" / label
    else:
        bank = root / environment.get("MEMORY_BANK", str(bank))
    lessons = list((bank / "global").glob("*.md"))
    explicit = bool(environment.get("MEMORY_BANK")) or (
        settings.family == "robotwin"
        and environment.get("RT_MEMORY_BANK", "robotwin_noreset")
        not in (
            "robotwin",
            "robotwin_noreset",
            "memory_bank_robotwin",
            "memory_bank_robotwin_noreset",
        )
    )
    checks.append(
        {
            "path": str(bank),
            "ok": bank.is_dir() if explicit else not bank.exists() or bank.is_dir(),
            "lessons": len(lessons),
            "initially_empty_allowed": True,
        }
    )
    if settings.one_shot or int(environment.get("FEWSHOT", "0")) > 0:
        examples = root / environment.get("FEWSHOT_BANK", "data/fewshot_bank")
        families = ("robotwin",) if settings.family == "robotwin" else ("pi05", "cosmos")
        approved = 0
        for family in families:
            for notes in (examples / family).glob("*/*/notes.json"):
                try:
                    data = json.loads(notes.read_text())
                    approved += int(
                        data.get("approved") is True and notes.with_name("exemplar.txt").is_file()
                    )
                except (OSError, ValueError, AttributeError):
                    continue
        checks.append({"path": str(examples), "ok": approved > 0, "approved_examples": approved})
    if settings.episodes != "smoke":
        if ":" in settings.episodes:
            fields = settings.episodes.split(":")
            valid = len(fields) == 3 and bool(fields[0]) and all(x.isdigit() for x in fields[1:])
            checks.append({"episode": settings.episodes, "ok": valid})
        else:
            path = root / settings.episodes
            valid = False
            if path.is_file():
                rows = [
                    line.strip()
                    for line in path.read_text().splitlines()
                    if line.strip() and not line.lstrip().startswith("#")
                ]
                valid = bool(rows) and all(
                    len(parts := row.split(":")) == 3
                    and bool(parts[0])
                    and all(x.isdigit() for x in parts[1:])
                    for row in rows
                )
            checks.append({"path": str(path), "ok": valid})
    return {
        "ok": all(item["ok"] for item in checks),
        "scope": "local resources only; model availability and simulator execution not tested",
        "family": settings.family,
        "supervision_backend": "paired_supervision",
        "benchmark": "robotwin" if settings.family == "robotwin" else "robocasa",
        "checks": checks,
    }
