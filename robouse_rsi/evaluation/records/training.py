"""Load complete, observed multimodal conversations without model dependencies."""

import io
import json
from copy import deepcopy
from pathlib import Path

from robouse_rsi.evaluation.records.experiments import resolve_artifact


def load_dialogue(path, *, include_ineligible=False):
    """Return processor-ready messages, tools and metadata; never invent a target."""
    from PIL import Image

    path = Path(path).resolve()
    sample = json.loads(path.read_text())
    if sample.get("format") != "vlm-dialogue-v1":
        raise ValueError("Not a VLM dialogue sample")
    if not sample["training"]["eligible"] and not include_ineligible:
        raise ValueError("Incomplete or reconstructed sample is excluded from training")
    root = next((p for p in path.parents if (p / "manifest.json").is_file()), None)
    if root is None:
        raise ValueError("Dialogue is not inside an experiment")
    sample = deepcopy(sample)
    for message in sample["messages"]:
        content = message.get("content")
        if not isinstance(content, list):
            continue
        normalized = []
        for block in content:
            kind = block.get("type") if isinstance(block, dict) else None
            if kind in {"text", "input_text", "output_text"}:
                normalized.append({"type": "text", "text": block["text"]})
            elif kind in {"image", "input_image", "image_url"}:
                ref = block.get("image", block.get("image_url"))
                if isinstance(ref, dict) and "url" in ref:
                    ref = ref["url"]
                if isinstance(ref, dict) and "artifact_ref" in ref:
                    image_path = (root / ref["artifact_ref"]).resolve()
                    # Validate the digest and containment before decoding.
                    resolved = resolve_artifact(root, ref)
                    if hasattr(resolved, "shape"):
                        image = Image.fromarray(resolved)
                    else:
                        image = Image.open(io.BytesIO(image_path.read_bytes())).copy()
                    normalized.append({"type": "image", "image": image})
                else:
                    raise ValueError("Training image is not a durable local attachment")
            else:
                normalized.append(block)
        message["content"] = normalized
    return sample
