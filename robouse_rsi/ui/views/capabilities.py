"""Read-only, bounded capability views for the workspaces; never load runtime factories.

Functional roles describe responsibilities, not a mandatory five-stage workflow.
Configured capabilities and sampled execution evidence are kept distinct. In
particular, a named method preset is not represented as a run's effective config.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from robouse_rsi.config.method.composition import with_component_file
from robouse_rsi.core.recording import CATEGORIES, SCHEMA_VERSION
from robouse_rsi.core.recording.format import is_interaction_layout, unpack_interaction
from robouse_rsi.evaluation.records.live import read_json
from robouse_rsi.utils.paths import PACKAGE_ROOT

MAX_CONFIG = 1024 * 1024
MAX_EVIDENCE_BYTES = 8 * 1024 * 1024
MAX_EVIDENCE_FILES = 96
MAX_EVIDENCE_EVENTS = 600
MAX_DIRECTORY_ENTRIES = 2048
MAX_EPISODES = 4
MAX_REFERENCES = 4

ROLE_FEATURES = (
    (
        "orchestration",
        "Orchestration",
        (
            ("agents_workflows", "Agents & workflows"),
            ("plans_recovery", "Plans & recovery"),
            ("supervision_handoff", "Supervision & handoff"),
            ("explore_freeze_test", "Exploration · freeze · test"),
        ),
    ),
    (
        "context",
        "Context",
        (
            ("history_demonstrations", "History & demonstrations"),
            ("selection_retrieval", "Selection & retrieval"),
            ("input_assembly", "Model input assembly"),
            ("knowledge_versions", "Knowledge & versions"),
        ),
    ),
    (
        "execution",
        "Execution",
        (
            ("action_chunks_policies", "Action chunks & policies"),
            ("persistent_python", "Persistent Python sessions"),
            ("skills_tools", "Skills & tool dispatch"),
            ("budgets_receipts", "Budgets & receipts"),
        ),
    ),
    (
        "evaluation",
        "Evaluation",
        (
            ("detection_verification", "Detection & verification"),
            ("diagnosis_evidence", "Diagnosis & evidence"),
            ("task_cost_metrics", "Task & cost metrics"),
            ("experiment_comparisons", "Experiment comparisons"),
        ),
    ),
    (
        "learning",
        "Learning",
        (
            ("experience_distillation", "Experience distillation"),
            ("skill_lesson_drafts", "Skill / lesson drafts"),
            ("revision_validation", "Revision & validation"),
            ("reusable_plans", "Reusable plans"),
        ),
    ),
)

METHODS = {
    "robo_probe": "RoboProbe",
    "robo_icl": "RoboICL",
    "pyrua_lean": "PyRUA-Lean",
    "hexa_shell": "HexaShell",
    "harness_vla": "HarnessVLA",
    "emerge_policy": "EMERGE-Policy",
    "spotter": "Spotter",
    "embodied_evo": "EmbodiedEVO",
}


def mapping(value):
    return value if isinstance(value, dict) else {}


def _path(root, relative):
    root = Path(root).resolve()
    relative = Path(relative)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("Capability path leaves the selected directory")
    path = root
    for part in relative.parts:
        path = path / part
        if path.is_symlink():
            raise ValueError("Capability metadata cannot be a symbolic link")
    return path


def _document(root, name):
    """Read only a fixed file inside the selected run, with no YAML includes."""
    path = _path(root, name)
    # Config symlinks are not snapshots and may reveal unrelated local content.
    if (Path(root) / name).is_symlink():
        raise ValueError("Capability metadata cannot be a symbolic link")
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_CONFIG + 1)
    except FileNotFoundError:
        return None
    if len(raw) > MAX_CONFIG:
        raise ValueError("Capability configuration exceeds 1 MiB display limit")
    if name.endswith((".yaml", ".yml")):
        import yaml

        try:
            value = yaml.safe_load(raw)
        except yaml.YAMLError as exc:
            raise ValueError("Invalid recorded YAML configuration") from exc
    else:
        value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("Capability metadata must be an object")
    return value


def _leaves(value):
    """Bound traversal, including recursive YAML aliases and unusually deep config."""
    result, pending, seen = [], [((), value)], set()
    while pending and len(result) < 1200:
        path, current = pending.pop()
        if len(path) > 12:
            continue
        if isinstance(current, (dict, list)):
            if id(current) in seen:
                continue
            seen.add(id(current))
            items = current.items() if isinstance(current, dict) else enumerate(current)
            pending.extend(((*path, str(key)), item) for key, item in list(items)[:300])
        else:
            result.append((".".join(path), current))
    return result


def _identity(manifest, config):
    raw = mapping(manifest.get("experiment")).get("method")
    if not isinstance(raw, str) or not raw:
        raw = mapping(config.get("experiment")).get("method")
    raw = raw if isinstance(raw, str) else ""
    normalized = re.sub(r"[-_ ]", "", raw).lower()
    aliases = {re.sub(r"[-_ ]", "", key): key for key in METHODS}
    aliases.update({re.sub(r"[-_ ]", "", label).lower(): key for key, label in METHODS.items()})
    aliases["emerge"] = "emerge_policy"
    key = aliases.get(normalized)
    return {"id": key or raw or None, "label": METHODS.get(key, raw or "Unspecified method")}, key


def _composition(document):
    candidate = mapping(document.get("composition"))
    if "roles" in document:
        candidate = document
    roles, components = candidate.get("roles"), candidate.get("components")
    if not isinstance(roles, dict) or not isinstance(components, dict):
        return None
    if set(roles) - {item[0] for item in ROLE_FEATURES}:
        raise ValueError("Unknown functional role in recorded composition")
    for names in roles.values():
        names = [names] if isinstance(names, str) else names
        if not isinstance(names, list) or any(
            not isinstance(n, str) or n not in components for n in names
        ):
            raise ValueError("Invalid functional role binding")
    return {
        "roles": roles,
        "components": components,
        "overrides": mapping(candidate.get("overrides")),
    }


def _configuration(root, manifest, errors):
    config = {}
    for name in ("config.yaml", "config.json"):
        try:
            value = _document(root, name)
            if value is not None:
                config = value
                break
        except (OSError, ValueError, UnicodeError) as exc:
            errors.append({"source": name, "error": str(exc)})
    method, preset = _identity(manifest, config)
    composition, label = None, "Recorded configuration"
    for source, value in (
        ("config.yaml / config.json", config),
        ("manifest.composition", manifest),
    ):
        try:
            composition = _composition(value)
        except (TypeError, ValueError) as exc:
            errors.append({"source": source, "error": str(exc)})
        if composition is not None:
            label = source
            break
    source = {"kind": "recorded_config" if config or composition else "unknown", "label": label}
    declaration = config
    runtime_keys = {
        "composition",
        "roles",
        "components",
        "method",
        "runtime",
        "agent",
        "workflow",
        "memory",
        "context",
        "execution",
        "verification",
        "learning",
        "supervision",
        "code_session",
        "knowledge",
        "harness",
        "arguments",
    }
    # Native overrides use different paths than composition presets. Do not merge
    # them: absent details in a partial recorded config remain unknown.
    if composition is None and preset and not (config.keys() & runtime_keys):
        # Only fixed, installed method names are accepted; never follow recorded paths.
        package = PACKAGE_ROOT / "methods" / preset
        try:
            declaration = _document(package, "settings.yaml") or {}
            declaration = with_component_file(declaration, package)
            composition = _composition(declaration)
            source = {
                "kind": "method_preset",
                "label": "Declared method preset · not effective runtime configuration",
            }
            label = f"Method preset: {preset}/settings.yaml"
        except (OSError, ValueError, UnicodeError) as exc:
            errors.append({"source": "method preset", "error": str(exc)})
    if source["kind"] == "unknown":
        source["label"] = "No recorded capability declaration"
    return method, config, declaration, composition, source, label


def _evidence(root, manifest, episode, errors):
    identifiers = manifest.get("episodes", [])
    if not isinstance(identifiers, list) or any(
        not isinstance(item, str)
        or not re.fullmatch(r"[A-Za-z0-9_.-]+", item)
        or item in {".", ".."}
        for item in identifiers
    ):
        raise ValueError("Invalid episode identifier")
    if episode and episode not in identifiers:
        raise ValueError("Unknown episode")
    selected = [episode] if episode else identifiers[-MAX_EPISODES:]
    if not isinstance(manifest.get("recording", {}), dict):
        raise ValueError("Invalid recording metadata")
    interaction_layout = is_interaction_layout(manifest)
    rows, used, files, truncated = [], 0, 0, len(selected) < len(identifiers) and not episode
    for identifier in reversed(selected):
        for category in sorted(CATEGORIES):
            if interaction_layout:
                try:
                    directory = _path(root, f"episodes/{identifier}/{category}")
                except ValueError:
                    errors.append(
                        {
                            "source": category,
                            "error": "Capability evidence cannot be a symbolic link",
                        }
                    )
                    continue
                candidates = []
                try:
                    with os.scandir(directory) as entries:
                        for index, entry in enumerate(entries):
                            if index >= MAX_DIRECTORY_ENTRIES:
                                truncated = True
                                break
                            if (
                                entry.name.endswith(".json")
                                and not entry.is_symlink()
                                and entry.is_file()
                            ):
                                candidates.append(entry.name)
                except FileNotFoundError:
                    continue
                for name in sorted(candidates, reverse=True)[:16]:
                    if (
                        files >= MAX_EVIDENCE_FILES
                        or used >= MAX_EVIDENCE_BYTES
                        or len(rows) >= MAX_EVIDENCE_EVENTS
                    ):
                        truncated = True
                        break
                    try:
                        path = _path(root, f"episodes/{identifier}/{category}/{name}")
                        size = path.stat().st_size
                        if size > MAX_CONFIG or used + size > MAX_EVIDENCE_BYTES:
                            truncated = True
                            continue
                        used += size
                        files += 1
                        document = _document(root, str(path.relative_to(root)))
                        if document.get("format") == "diagnostics-v1":
                            events = document.get("events", [])
                        elif document.get("format") in {"vlm-dialogue-v1", "robot-trajectory-v1"}:
                            # These training-only layouts are not the canonical interaction feed.
                            continue
                        else:
                            events = unpack_interaction(document)
                        if not isinstance(events, list):
                            raise ValueError("Invalid capability evidence events")
                        rows.extend(_valid_rows(events, identifier, category))
                    except (OSError, ValueError, TypeError, KeyError) as exc:
                        errors.append(
                            {
                                "source": f"episodes/{identifier}/{category}/{name}",
                                "error": str(exc),
                            }
                        )
                truncated |= len(candidates) > 16
            else:
                name = f"episodes/{identifier}/{category}.jsonl"
                try:
                    path = _path(root, name)
                    if (Path(root) / name).is_symlink():
                        raise ValueError("Capability evidence cannot be a symbolic link")
                    with path.open("rb") as stream:
                        size = os.fstat(stream.fileno()).st_size
                        start = max(0, size - 256 * 1024)
                        stream.seek(start)
                        if start:
                            stream.readline()
                            truncated = True
                        raw = stream.read(min(256 * 1024, max(0, MAX_EVIDENCE_BYTES - used)))
                    used += len(raw)
                    files += 1
                    events = []
                    for line in raw.splitlines(keepends=True):
                        if not line.endswith(b"\n"):
                            continue
                        try:
                            events.append(json.loads(line))
                        except (ValueError, UnicodeError):
                            errors.append(
                                {"source": name, "error": "Malformed capability evidence record"}
                            )
                    rows.extend(_valid_rows(events, identifier, category))
                except FileNotFoundError:
                    continue
                except (OSError, ValueError, TypeError, KeyError) as exc:
                    errors.append({"source": name, "error": str(exc)})
    rows.sort(key=lambda row: row["sequence"], reverse=True)
    truncated |= len(rows) > MAX_EVIDENCE_EVENTS
    return rows[:MAX_EVIDENCE_EVENTS], {
        "events": min(len(rows), MAX_EVIDENCE_EVENTS),
        "files": files,
        "bytes": used,
        "truncated": truncated,
        "episodes": selected,
        "label": "Bounded sample of recorded events",
    }


def _valid_rows(rows, episode, category):
    for row in rows:
        if (
            not isinstance(row, dict)
            or row.get("schema_version") != SCHEMA_VERSION
            or row.get("episode_id") != episode
            or row.get("category") != category
            or type(row.get("sequence")) is not int
            or not isinstance(row.get("event_id"), str)
            or not isinstance(row.get("event"), str)
            or not isinstance(row.get("data"), dict)
        ):
            raise ValueError("Invalid capability evidence scope or schema")
    return rows


def _role_features(composition, source_label):
    """Index feature records by ID while retaining their display order under each role."""
    roles, features = [], {}
    bindings = composition["roles"] if composition else {}
    for role_id, label, rows in ROLE_FEATURES:
        active = role_id in bindings
        role = {
            "id": role_id,
            "label": label,
            "state": "enabled" if active else "disabled" if composition else "unknown",
            "summary": "",
            "implementations": [],
            "features": [],
            "sources": [source_label] if composition else [],
        }
        for feature_id, feature_label in rows:
            feature = {
                "id": feature_id,
                "label": feature_label,
                "state": "disabled" if composition else "unknown",
                "summary": "Not declared in this composition"
                if composition
                else "Not established by the available recording",
                "evidence": [],
                "evidence_count": 0,
                "sources": [],
                "implementations": [],
            }
            role["features"].append(feature)
            features[feature_id] = feature
        if composition:
            names = bindings.get(role_id, [])
            for name in [names] if isinstance(names, str) else names:
                spec = mapping(composition["components"].get(name))
                implementation = spec.get("implementation")
                if isinstance(implementation, str) and implementation in {"code", "model"}:
                    role["implementations"].append(implementation.title())
            role["implementations"] = sorted(set(role["implementations"]))
        roles.append(role)
    return roles, features


def _apply_declarations(declaration, config, composition, enable, roles, source_label):
    """Apply preset and recorded settings, returning the effective learning restrictions."""
    bindings = composition["roles"] if composition else {}
    recorded = _leaves(config)
    # Explicit recorded options take priority over method preset defaults.
    flattened = dict(_leaves(declaration))
    flattened.update(recorded)
    paths = set(flattened)
    values = list(flattened.values())
    tools = {
        value
        for path, value in flattened.items()
        if "allowed_tools." in path and isinstance(value, str)
    }
    runner = mapping(declaration.get("runner")).get("name")
    runtime = mapping(config.get("runtime")).get("kind")
    workflow = mapping(config.get("method")).get("name")
    native = runner in {"python_cells", "robot_cells"} or runtime == "native_policy"
    supervision = (
        runner == "supervised_policy"
        or runtime == "window_supervision"
        or workflow == "window_supervision"
    )
    meaningful = {
        path for path, value in flattened.items() if value is not None and value is not False
    }
    history = "context" in bindings or any(
        "memory" in path or "history" in path for path in meaningful
    )
    knowledge = any("knowledge" in path or ".experience." in path for path in meaningful) or bool(
        tools & {"knowledge.read", "knowledge.write", "knowledge.freeze"}
    )
    checks = any("verification" in path or ".checks." in path for path in meaningful)
    if "orchestration" in bindings or runner or workflow or config.get("agent"):
        enable("agents_workflows", "Agent or workflow declared")
    if any(".plan." in path or ".recovery." in path for path in paths) or any(
        tool.startswith("plan.") for tool in tools
    ):
        enable("plans_recovery", "Plan or recovery controls declared")
    if supervision or any(".delegates." in path for path in paths):
        enable("supervision_handoff", "Window supervision or task delegation declared")
    if history:
        enable("history_demonstrations", "History or demonstration context declared")
        enable("input_assembly", "Context contributes to model input")
    if any("memory" in path or "history" in path or "images_max" in path for path in meaningful):
        enable("selection_retrieval", "History selection or image window declared")
    if knowledge:
        enable(
            "knowledge_versions",
            "Knowledge or experience storage declared; publication is not implied",
        )
    if (
        any(value == "action_chunk" for value in values)
        or any(".policies." in path for path in paths)
        or "robot.execute_chunk" in tools
        or any("action_horizon" in path for path in paths)
    ):
        enable("action_chunks_policies", "Action policy or chunk execution declared")
    if native or any("code_session" in path for path in meaningful):
        enable("persistent_python", "Persistent code session declared")
    if tools or native or any(".skills." in path or ".robot_api." in path for path in paths):
        enable("skills_tools", "Tool or skill dispatch declared")
    budget_fields = {
        "max_steps",
        "max_policy_steps",
        "max_decisions",
        "max_tool_calls",
        "max_wall_seconds",
        "max_executions",
        "max_turns",
        "max_total_tokens",
    }
    if any(
        value is not None and not budget_fields.isdisjoint(path.split("."))
        for path, value in flattened.items()
    ):
        enable("budgets_receipts", "Execution or model budget declared")
    if checks or supervision:
        enable(
            "detection_verification",
            "Verifier or supervision checks declared; no task success is inferred",
        )
        enable("diagnosis_evidence", "Verification or intervention evidence is supported")
    learning_off, readonly = _apply_learning_declarations(
        flattened, recorded, tools, "learning" in bindings, enable
    )
    _mark_overridden_roles(roles, composition)
    if learning_off:
        for feature in roles[-1]["features"]:
            feature.update(
                state="disabled",
                summary="Read-only test phase"
                if readonly
                else "Exploration and distillation are switched off",
                sources=["Recorded configuration" if recorded else source_label],
            )

    return learning_off, readonly


def _apply_learning_declarations(flattened, recorded, tools, learning_bound, enable):
    """Resolve the learning phase and the capabilities it permits from the effective settings."""
    readonly = any(
        (path.endswith("knowledge.access") and value == "read")
        or (path.endswith("knowledge_access") and value in {"read", "readonly"})
        or (path.endswith("code_session.phase") and value == "test")
        for path, value in flattened.items()
    )
    writable = "knowledge.write" in tools and not readonly
    exploration_flags = [
        (path, value)
        for path, value in flattened.items()
        if path.endswith(("explore_before_execute", "summarize_experience"))
    ]
    # A false recorded flag must override a differently located preset flag.
    for option in ("explore_before_execute", "summarize_experience"):
        actual = [value for path, value in recorded if path.endswith(option)]
        if actual:
            exploration_flags = [
                (path, value) for path, value in exploration_flags if not path.endswith(option)
            ] + [(option, actual[-1])]
    explore = any(
        value is True
        for path, value in exploration_flags
        if path.endswith("explore_before_execute")
    )
    distill = any(
        value is True for path, value in exploration_flags if path.endswith("summarize_experience")
    )
    if (
        "knowledge.freeze" in tools
        or explore
        or any(path.endswith("code_session.phase") for path in flattened)
    ):
        enable("explore_freeze_test", "Exploration, freeze, or test phase controls declared")
    if (
        (learning_bound or distill)
        and not readonly
        and (writable or distill or any("distiller.factory" in path for path in flattened))
    ):
        enable(
            "experience_distillation",
            "Knowledge generation from experience is declared; no parameter training is implied",
        )
        enable(
            "skill_lesson_drafts",
            "Skill or lesson publication is declared; correctness is not implied",
        )
    if learning_bound and any("grounded_plan" in str(value) for value in flattened.values()):
        enable("reusable_plans", "Reusable grounded plan generation declared")
    if learning_bound and any("revision" in path or "validation" in path for path in flattened):
        enable("revision_validation", "Knowledge revision or validation workflow declared")
    learning_off = readonly or (
        learning_bound and bool(exploration_flags) and not explore and not distill and not writable
    )
    return learning_off, readonly


def _mark_overridden_roles(roles, composition):
    # A compiled composition may retain flat backend overrides. Their paths are
    # backend-specific; this reader does not compile or execute configuration.
    # Keep affected declarations unknown rather than ignoring removal/ablation.
    override_roles = {
        "agent": {"orchestration", "context", "learning", "evaluation"},
        "workflow": {"orchestration", "context", "evaluation"},
        "memory": {"context"},
        "context": {"context"},
        "execution": {"execution", "context"},
        "verification": {"evaluation", "orchestration"},
        "learning": {"learning", "orchestration"},
    }
    affected = set()
    for path, _ in _leaves(mapping(composition).get("overrides", {})):
        for section, groups in override_roles.items():
            if section in path.split("."):
                affected.update(groups)
    for group in roles:
        if group["id"] not in affected:
            continue
        group["implementations"] = []
        for feature in group["features"]:
            feature.update(
                state="unknown",
                implementations=[],
                summary="Recorded backend overrides require effective configuration; not inferred from base components",
                sources=["Recorded composition.overrides"],
            )


def _event_features(row):
    """Map one recorded event to every capability it demonstrates."""
    data = row["data"]
    operation = data.get("name") or data.get("tool") or data.get("operation") or ""
    operation = operation if isinstance(operation, str) else ""
    event = row["event"]
    token = f"{event} {operation}".lower()
    matches = set()
    if event.startswith(("memory.", "context.")):
        matches.update(("history_demonstrations", "selection_retrieval", "input_assembly"))
    if row["category"] == "runtime":
        if event == "context_window":
            matches.update(("history_demonstrations", "selection_retrieval", "input_assembly"))
        elif event in {"image_budget", "head_calibration_context"}:
            matches.add("input_assembly")
        elif event == "train_reference_checks":
            matches.add("history_demonstrations")
    if (
        event.startswith("plan.")
        or event == "emerge.updated"
        or operation in {"plan.read", "plan.push", "plan.resolve", "plan.revise"}
    ):
        matches.add("plans_recovery")
    if event in {
        "screen",
        "judgment",
        "verification",
        "repair",
        "intervention.requested",
        "policy_window",
        "terminal_screen",
    }:
        matches.update(("supervision_handoff", "detection_verification", "diagnosis_evidence"))
    if event.startswith(("verification.", "diagnosis.")):
        matches.update(("detection_verification", "diagnosis_evidence"))
    if (
        event.startswith(("code_policy.cell", "robot_cells.cell", "code_dialogue."))
        or operation == "python.execute"
    ):
        matches.update(("persistent_python", "skills_tools"))
    if row["category"] == "policy" or operation == "robot.execute_chunk":
        matches.add("action_chunks_policies")
    if event.startswith(("knowledge.", "experience.snapshot")) or operation in {
        "knowledge.read",
        "knowledge.write",
        "knowledge.freeze",
    }:
        matches.add("knowledge_versions")
    if operation == "knowledge.write" or event in {
        "knowledge.written",
        "knowledge.published",
        "publication",
    }:
        matches.add("skill_lesson_drafts")
    if operation == "knowledge.freeze" or event in {"knowledge.frozen", "exploration.finished"}:
        matches.add("explore_freeze_test")
    if event in {"reflection", "distillation.completed", "experience.distilled"}:
        matches.add("experience_distillation")
    if event in {"knowledge.revised", "knowledge.validated"}:
        matches.add("revision_validation")
    if event in {"plan.published", "grounded_plan.created"}:
        matches.add("reusable_plans")
    if event == "request.submitted":
        matches.add("input_assembly")
    if event in {"usage.reported", "benchmark.scored"}:
        matches.add("task_cost_metrics")
    if "budget" in token or event == "motion.planned":
        matches.add("budgets_receipts")
    return matches


def _summarize_role(role, composition, learning_off):
    states = [feature["state"] for feature in role["features"]]
    count = states.count("enabled")
    if count:
        role["state"] = "enabled"
    elif "unknown" in states:
        role["state"] = "unknown"
    else:
        role["state"] = "disabled"

    if count:
        role["summary"] = f"{count} of 4 capabilities configured or observed"
    elif role["id"] == "learning" and learning_off:
        role["summary"] = "Switched off in this configuration"
    elif composition:
        role["summary"] = "Not declared in this composition"
    else:
        role["summary"] = "Not established by the available recording"
    role["implementations"] = sorted(
        set(
            role["implementations"]
            + [item for feature in role["features"] for item in feature["implementations"]]
        )
    )


def capabilities(root, manifest, episode=None):
    """Project declared roles and observed evidence without modifying the run."""
    root = Path(root).resolve()
    errors = []
    method, config, declaration, composition, source, source_label = _configuration(
        root, manifest, errors
    )
    roles, features = _role_features(composition, source_label)

    def enable(key, reason, provenance=source_label, implementation=None):
        feature = features[key]
        feature.update(state="enabled", summary=reason)
        if provenance not in feature["sources"]:
            feature["sources"].append(provenance)
        if implementation and implementation not in feature["implementations"]:
            feature["implementations"].append(implementation)

    learning_off, readonly = _apply_declarations(
        declaration, config, composition, enable, roles, source_label
    )
    events, scope = _evidence(root, manifest, episode, errors)
    for row in events:
        for key in _event_features(row):
            feature = features[key]
            # Evidence can establish a capability even if an old preset differs.
            enable(
                key,
                "Observed in recorded events",
                "Recorded event sample",
            )
            feature["evidence_count"] += 1
            if len(feature["evidence"]) < MAX_REFERENCES:
                feature["evidence"].append(
                    {
                        "event_id": row["event_id"],
                        "episode_id": row["episode_id"],
                        "category": row["category"],
                        "title": row["event"],
                    }
                )
    # Historical writes never grant publication rights in a read-only test.
    if learning_off:
        for feature in roles[-1]["features"]:
            feature.update(
                state="disabled",
                summary="Read-only test phase; historical evidence does not enable publication"
                if readonly
                else "Exploration and distillation are switched off",
            )
    try:
        result = read_json(
            _path(root, f"episodes/{episode}/result.json" if episode else "result.json"), {}
        )
        task = mapping(mapping(result).get("task"))
        metrics = mapping(mapping(result).get("metrics"))
        if task.get("success") is not None or task.get("score") is not None or metrics:
            enable(
                "task_cost_metrics",
                "Recorded task or usage metrics are available; unreported values remain unknown",
                "Recorded result.json",
                "Code",
            )
    except (OSError, ValueError) as exc:
        errors.append({"source": "result.json", "error": str(exc)})
    for role in roles:
        _summarize_role(role, composition, learning_off)
    return {
        "method": method,
        "source": source,
        "roles": roles,
        "errors": errors[:30],
        "evidence_scope": scope,
    }
