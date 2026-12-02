import json
import re


def examples_payload(entries, *, family, task, bank, max_images=0, image_offset=0):
    """Render selected examples with numbered native image attachments; never read files.

    The caller supplies validated entries, normally from
    the configured supervision example loader. ``image_offset``
    is the number of attachments preceding this block in the final request.
    """
    if any(type(value) is not int or value < 0 for value in (max_images, image_offset)):
        raise ValueError("Example image budgets and offsets must be nonnegative integers")
    text = examples_text(entries, family=family, task=task, bank=bank, max_images=max_images)
    images = []

    def attach(match):
        path = match.group(1)
        if path not in images:
            images.append(path)
        number = image_offset + images.index(path) + 1
        return f"[Worked-example image: attachment {number}]"

    text = re.sub(r"\[\[IMAGE:([^\]]+)\]\]", attach, text)
    if max_images and len(images) > max_images:
        raise ValueError(
            f"Worked examples require {len(images)} core images, exceeding max_images={max_images}"
        )
    return {
        "prompt": text,
        "images": images,
        "example_ids": [entry.id for entry in entries],
        "examples": [
            {
                "id": entry.id,
                "source": entry.source,
                "family": entry.content.data["family"],
                "task": entry.scope.key,
                "kind": entry.content.data["kind"],
            }
            for entry in entries
        ],
    }


def examples_text(entries, *, family, task, bank, max_images=0, images_as="markers"):
    if not entries:
        return ""
    lines = []

    def emit(text):
        lines.append(text)

    example_count = len(entries)
    emit(
        f"WORKED EXAMPLE{'S' if example_count > 1 else ''} ({example_count}). "
        "Each one is a past episode, "
        + (
            "from another scene with the objects in other places"
            if family in ("robotwin", "robodojo")
            else "from a different kitchen with the objects in other places"
        )
        + ", "
        "shown in time order with the pictures, the numbers and the decisions that were made. "
        "Copy the way of reasoning and the shape of the repair. Never copy a coordinate, a pixel "
        "or an offset from an example: read those off the live pictures and numbers only. "
        "Most windows of the examples were passed as ok; that is the normal case.\n"
    )
    bodies = [entry.content.data["body"] for entry in entries]
    if max_images > 0:
        # drop optional frames (caption line + marker line) until the block fits: episode-end and
        # start context first, then mid/before, then repair checkpoints; core stage pictures stay.
        for pattern in (
            r"\[Context\] The last recorded[^\n]*\n\[\[IMAGE:[^\]]+\]\]\n",
            r"\[Context\] The first window[^\n]*\n\[\[IMAGE:[^\]]+\]\]\n",
            r"\[Context\][^\n]*\n\[\[IMAGE:[^\]]+\]\]\n",
            r"\[Repair checkpoint[^\n]*\n\[\[IMAGE:[^\]]+\]\]\n",
        ):
            for j in range(len(bodies) - 1, -1, -1):
                while sum(b.count("[[IMAGE:") for b in bodies) > max_images and re.search(
                    pattern, bodies[j]
                ):
                    bodies[j] = re.sub(pattern, "", bodies[j], count=1)
    for i, entry in enumerate(entries, 1):
        notes = entry.content.data["notes"]
        kind = entry.content.data["kind"]
        example_task = entry.scope.key
        body = bodies[i - 1]
        for key in ("DIAG_PASS", "NOTE_PASS", "NOTE_FAULT", "NOTE_AFTER"):
            value = str(notes.get(key.lower(), "")).strip()
            if key.startswith("NOTE") and value:
                value = "Commentary: " + value
            body = body.replace("{" + key + "}", value)
        # the released bank stores picture paths relative to the bank root; make them absolute
        body = re.sub(
            r"\[\[IMAGE:(?!/)([^\]]+)\]\]", lambda m: f"[[IMAGE:{bank}/{m.group(1)}]]", body
        )
        if images_as == "paths":
            body = re.sub(r"\[\[IMAGE:([^\]]+)\]\]", r"(example picture, open it: \1)", body)
        same = "the same task" if example_task == task else f"a related task ({example_task})"
        same += ", a repair" if kind == "repair" else ", the policy was rightly left alone"
        emit(f"=== Worked example {i} of {example_count}: {same} ===")
        emit(body.rstrip())
        emit(f"=== End of worked example {i} ===\n")
    emit("Everything below this line is the LIVE episode you are judging.\n")
    return "\n".join(lines)


def repair_example_text(
    candidate, destination, context_frames, pass_telemetry, fault_telemetry, *, has_after
):
    body = f"""Task instruction of the example episode: {candidate["instruction"]}

{context_frames.get("start", "")}
[Example, stage 1 of 3] An earlier window of that episode. Overview image (one row per camera, left to right in time):
[[IMAGE:{destination}/pass.png]]
{pass_telemetry}
Verdict that was given: {_verdict_json(candidate["va"])}
{{NOTE_PASS}}

{context_frames.get("before", "")}
[Example, stage 2 of 3] A later window of the same episode:
[[IMAGE:{destination}/fault.png]]
{fault_telemetry}
Verdict and plan that were given: {_verdict_json(candidate["vb"])}
Execution log of that plan:
{chr(10).join(candidate["log"])}
{context_frames.get("ckpt", "")}{{NOTE_FAULT}}

"""
    if has_after:
        body += f"""[Example, stage 3 of 3] The window right after the hand-back to the policy:
[[IMAGE:{destination}/after.png]]
{{NOTE_AFTER}}
"""
    else:
        body += "[Example, stage 3 of 3] No further window: the episode ended during the hand-back.\n{NOTE_AFTER}\n"
    body += context_frames.get("end", "")
    body = re.sub(r"\n{3,}", "\n\n", body)
    return body


def _verdict_json(verdict):
    return json.dumps(
        {key: verdict.get(key) for key in ("verdict", "diagnosis", "plan")}, ensure_ascii=False
    )


def pass_example_text(
    candidate, destination, context_frames, middle_frames, first_telemetry, second_telemetry
):
    body = f"""Task instruction of the example episode: {candidate["instruction"]}
(In this episode the monitor never intervened. A fast local check flagged these windows as unusual; the monitor looked and passed them.)

{context_frames.get("start", "")}
[Example, stage 1 of 3] A flagged window. Overview image (one row per camera, left to right in time):
[[IMAGE:{destination}/pass.png]]
{first_telemetry}
Verdict that was given: {_verdict_json(candidate["va"])}
{{NOTE_PASS}}

{middle_frames}[Example, stage 2 of 3] A later flagged window of the same episode:
[[IMAGE:{destination}/pass2.png]]
{second_telemetry}
Verdict that was given: {_verdict_json(candidate["vb"])}
{{NOTE_FAULT}}

"""
    if candidate["imgs"][2]:
        body += f"[Example, stage 3 of 3] The last window of the episode, the policy still on its own:\n[[IMAGE:{destination}/end.png]]\n{{NOTE_AFTER}}\n"
    else:
        body += "[Example, stage 3 of 3] No later window was recorded.\n{NOTE_AFTER}\n"
    return body
