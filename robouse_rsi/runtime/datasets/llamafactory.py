import json
from pathlib import Path

from robouse_rsi.evaluation.records.experiments import resolve_artifact
from robouse_rsi.utils.io.json import atomic_json

FORMAT = "llamafactory-sharegpt-v1"


def _dump(value):
    return json.dumps(value, ensure_ascii=False)


def _content(value, root, images):
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if not isinstance(value, list):
        raise ValueError("Message content must be text or supported multimodal blocks")
    parts = []
    for block in value:
        kind = block.get("type") if isinstance(block, dict) else None
        if kind in {"text", "input_text", "output_text"}:
            parts.append(block["text"])
        elif kind in {"image", "input_image", "image_url"}:
            ref = block.get("image", block.get("image_url"))
            if isinstance(ref, dict) and "url" in ref:
                ref = ref["url"]
            if not isinstance(ref, dict) or "artifact_ref" not in ref:
                raise ValueError("Training image must be a durable local attachment")
            # Validate containment and digest using the same reader as raw interactions.
            resolve_artifact(root, ref)
            path = (root / ref["artifact_ref"]).resolve()
            from PIL import Image

            with Image.open(path) as image:
                image.verify()
            images.append(path.relative_to(root.resolve()).as_posix())
            parts.append("<image>")
        else:
            raise ValueError(f"Unsupported training content block: {kind}")
    return "\n".join(parts)


def sharegpt(sample, root):
    """Normalize one eligible request/response; never export adapter-only targets."""
    if not sample["training"]["eligible"]:
        raise ValueError("Incomplete context or no observed provider response")
    messages = sample["messages"]
    if sample["training"]["target_message_index"] != len(messages) - 1:
        raise ValueError("Training target must be the final assistant message")
    images = []
    conversations = []
    system = []
    tags = {"user": "human", "assistant": "gpt", "tool": "observation"}
    for index, message in enumerate(messages):
        role = message.get("role")
        text = _content(message.get("content"), Path(root), images)
        if role == "system":
            if conversations:
                raise ValueError(
                    "System instructions inside conversation require explicit conversion"
                )
            system.append(text)
            continue
        if role not in tags:
            raise ValueError(f"Unsupported message role: {role}")
        tag = tags[role]
        if message.get("tool_calls"):
            if role != "assistant" or (
                text and sample["training"].get("projection") != "responses_public_v1"
            ):
                raise ValueError("Mixed text/tool-call response requires explicit conversion")
            calls = []
            for call in message["tool_calls"]:
                function = call["function"]
                arguments = function["arguments"]
                if isinstance(arguments, str):
                    arguments = json.loads(arguments)
                calls.append({"name": function["name"], "arguments": arguments})
            if text:
                # ShareGPT has no second output slot for public commentary plus
                # calls. Keep both, in order, in a single assistant target.
                blocks = [f"<tool_call>\n{_dump(call)}\n</tool_call>" for call in calls]
                text = "\n".join([text, *blocks])
            else:
                tag, text = "function_call", _dump(calls[0] if len(calls) == 1 else calls)
        # ShareGPT alternates input/output groups. Tool feedback followed by a
        # fresh sensor/user message is one input group, not a missing assistant.
        # Preserve the role boundary as text; exact API roles remain in the log.
        # Never merge the target with a historical assistant output.
        if (
            conversations
            and tag in {"human", "observation"}
            and conversations[-1]["from"] in {"human", "observation"}
        ):
            boundary = "\n" if tag == conversations[-1]["from"] else f"\n\n[{role}]\n"
            conversations[-1]["value"] += boundary + text
        else:
            conversations.append({"from": tag, "value": text})
        if index == len(messages) - 1 and role != "assistant":
            raise ValueError("Missing assistant target")
    if len(conversations) % 2 or not conversations:
        raise ValueError("ShareGPT requires alternating input/output turns")
    for index, turn in enumerate(conversations):
        allowed = {"human", "observation"} if index % 2 == 0 else {"gpt", "function_call"}
        if turn["from"] not in allowed:
            raise ValueError("Conversation roles do not alternate in ShareGPT order")
    # API-level output constraints have no dedicated ShareGPT column. Render
    # them as explicit system instructions and retain their source in index.json.
    constraints = {
        k: sample[k] for k in ("response_format", "text", "tool_choice") if sample.get(k)
    }
    if constraints:
        system.append("Response constraints supplied with this request:\n" + _dump(constraints))
    if sum(turn["value"].count("<image>") for turn in conversations) != len(images):
        raise ValueError("Image placeholders must match image attachments one for one")
    if any("<image>" in item for item in system):
        raise ValueError("System image placeholders are not supported")
    return {
        "conversations": conversations,
        "images": images,
        "system": "\n\n".join(system),
        "tools": _dump(sample["tools"]) if sample.get("tools") else "",
    }


def export_episode(root, episode_id, samples, *, output_root=None):
    """Write a standard JSON array plus a separate provenance/exclusion index."""
    root = Path(root)
    output_root = Path(output_root) if output_root is not None else root
    directory = output_root / "llm" / episode_id
    directory.mkdir(parents=True, exist_ok=True)
    exported = []
    index = []
    samples = sorted(samples, key=lambda pair: pair[1]["metadata"]["events"][0]["sequence"])
    for path, sample in samples:
        metadata = {
            **sample["metadata"],
            "interaction_path": path.relative_to(root).as_posix(),
        }
        entry = {
            "row": None,
            "metadata": metadata,
            "training": sample["training"],
            "request_options": {
                key: sample[key]
                for key in ("response_format", "text", "tool_choice")
                if key in sample
            },
        }
        try:
            value = sharegpt(sample, root)
        except (ValueError, OSError, KeyError, TypeError) as exc:
            entry["excluded_reason"] = str(exc)
        else:
            entry["row"] = len(exported)
            exported.append(value)
        index.append(entry)
    atomic_json(directory / "samples.json", exported)
    atomic_json(
        directory / "index.json",
        {
            "format": FORMAT,
            "purpose": "model_distillation",
            "samples": index,
        },
    )
    # Replace old derived samples only; source interactions and images stay intact.
    for path in directory.glob("round-*.json"):
        path.unlink()
    return {
        "llm_format": FORMAT,
        **(
            {"llm_projection": "responses_public_v1"}
            if any(entry["training"].get("projection") == "responses_public_v1" for entry in index)
            else {}
        ),
        "llm_purpose": "model_distillation",
        "llm_samples": len(exported),
        "eligible_llm_samples": len(exported),
        "excluded_llm_samples": len(samples) - len(exported),
        "llm_path": directory.relative_to(output_root).as_posix(),
        "llm_dataset": f"robouse_rsi_{episode_id}",
        "llm_file": (directory / "samples.json").relative_to(output_root).as_posix(),
        "llm_index": (directory / "index.json").relative_to(output_root).as_posix(),
    }


def write_catalog(root, datasets):
    root = Path(root)
    directory = root / "llm"
    directory.mkdir(parents=True, exist_ok=True)
    atomic_json(
        directory / "dataset_info.json",
        {
            data["llm_dataset"]: {
                "file_name": str(Path(data["llm_file"]).relative_to("llm")),
                "formatting": "sharegpt",
                "columns": {
                    "messages": "conversations",
                    "images": "images",
                    "system": "system",
                    "tools": "tools",
                },
            }
            for data in datasets.values()
            if data["llm_samples"]
        },
    )
    # Staging may hardlink an earlier README: replace, never mutate that inode.
    (directory / "README.md").unlink(missing_ok=True)
    (directory / "README.md").write_text(
        "# Recorded model conversations\n\n"
        "`dataset_info.json` registers nonempty ShareGPT datasets. Each episode has a "
        "`samples.json` array. Its `index.json` maps calls to rows, gives reasons for "
        "omissions, and links to the recorded exchanges through `interaction_path`. "
        "Check the task outcome when selecting conversations from failed episodes.\n\n"
        "To fine-tune with LLaMA-Factory, select a registered dataset and the template for "
        "your model. Replace the example paths with the paths for your run.\n\n"
        "```yaml\ndataset_dir: /absolute/path/to/run/llm\n"
        "media_dir: /absolute/path/to/run\n"
        "dataset: robouse_rsi_episode_000\n"
        "mask_history: true\ntrain_on_prompt: false\n```\n\n"
        "Keep the run directory together when moving these files. Image references use the "
        "run artifacts. API output constraints appear in the system message, and image "
        "placeholders follow the original request order.\n",
        encoding="utf-8",
    )
