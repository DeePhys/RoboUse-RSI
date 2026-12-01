# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by RoboUse-RSI.
"""Load expert references and assemble their fixed dialogue context."""

import hashlib
import json
import os
from copy import deepcopy
from pathlib import Path

from robouse_rsi.config.image_profiles import image_encoding
from robouse_rsi.config.robots.robodojo_observation import CAMERAS
from robouse_rsi.context.assembly.observation_images import image_layout_content
from robouse_rsi.context.assembly.reference_messages import tool_reference_messages
from robouse_rsi.context.protocols.tool_calls import omitted_interval
from robouse_rsi.integrations.benchmarks.references.robodojo.reference_prepare import (
    prepare_tool_reference,
)
from robouse_rsi.utils.image.processing import image_size, prompt_image


def restore_reference_checks(demo, demo_path):
    """Read a matching audit for a portable bundle whose sources are unavailable."""
    from robouse_rsi.integrations.benchmarks.references.robodojo.reference_bundle import (
        is_reference_bundle,
    )

    if not demo or not is_reference_bundle(demo):
        return
    data_root = Path(os.environ.get("ROBOUSE_RSI_DATA_ROOT", ".")).expanduser()
    sources = []
    for item in demo.get("episodes", []):
        source = Path(item.get("source_file", "")).expanduser()
        sources.append(source if source.is_absolute() else data_root / source)
    if not sources or not any(not source.is_file() for source in sources):
        return
    if not demo_path:
        return
    verification_path = Path(demo_path).with_name("verification.json")
    if not verification_path.is_file():
        return
    candidate = json.loads(verification_path.read_text(encoding="utf-8"))
    if candidate.get("passed") is True and candidate.get("source_sha256") == demo.get("sha256"):
        return candidate


def load_reference(demo_path, config):
    """Load and validate an optional expert reference and its portable audit."""
    checks = None
    demo = None
    if demo_path:
        demo = json.loads(Path(demo_path).read_text(encoding="utf-8"))
        from robouse_rsi.config.icl_tasks import supported_task

        if not supported_task(demo.get("task")):
            raise ValueError("This smoke demonstration requires a supported task")
        from robouse_rsi.integrations.benchmarks.references.robodojo.reference_bundle import (
            is_reference_bundle,
            validate_bundle,
        )

        if is_reference_bundle(demo):
            if config is None or config.demo_message_format != "tool_calls":
                raise ValueError(
                    "TRAIN bundles require the dialogue harness with tool-call demonstrations"
                )
            validate_bundle(demo)
            # Prefer a persisted source audit only for portable bundles
            # whose original HDF5 is unavailable.  When every source is
            # local, dialogue_policy re-reads and verifies the HDF5.
            checks = restore_reference_checks(demo, demo_path)
        elif len(demo["examples"]) != 5:
            raise ValueError("Exactly five demo examples required")
        if demo.get("variant") == "train_action_chunks_world_ee_delta_v1" and config is None:
            raise ValueError(
                "Action tensor demonstrations require the dialogue harness; bounded mode would omit actions"
            )

    return demo, checks


def build_reference_context(
    *,
    reference,
    checks,
    base_prompt,
    config,
    observation,
    step,
    head_calibration,
    convert_tensor,
):
    """Build a verified fixed TRAIN prefix and optional live camera calibration."""
    from robouse_rsi.integrations.benchmarks.references.robodojo.reference_bundle import (
        is_reference_bundle,
        validate_bundle,
    )

    bundle = bool(reference and is_reference_bundle(reference))
    if bundle:
        validate_bundle(reference)
        if not checks:
            from robouse_rsi.integrations.benchmarks.references.robodojo.reference_checks import (
                verify_training_manifest,
            )

            checks = verify_training_manifest(reference)
        if not checks.get("passed") or checks.get("source_sha256") != reference["sha256"]:
            raise ValueError("Bundle requires verified independent TRAIN sources")
    demos = reference["episodes"] if bundle else ([reference] if reference else [])
    reports = checks["episodes"] if bundle else [checks]
    if bundle and (
        len(reports) != len(demos)
        or any(
            not report or not report.get("passed") or report.get("source_sha256") != demo["sha256"]
            for demo, report in zip(demos, reports)
        )
    ):
        raise ValueError("Bundle requires a matching checked report for every TRAIN episode")
    train_calibrations = []
    system_parts = [base_prompt]
    instruction = observation["instruction"]
    task_prompt = "TASK:\n" + instruction
    if config.official_task_prompt:
        task_prompt += "\n\n" + config.official_task_prompt
    prefix = [{"type": "input_text", "text": task_prompt}]
    system_parts.extend(part["text"] for part in image_layout_content(config.image_layout))
    instruction_matches_reference = instruction in config.reference_instruction_aliases
    if reference and reference["instruction"] != instruction and not instruction_matches_reference:
        raise ValueError("Demo task mismatch")
    if reference and config.fixed_predict_horizon:
        if any(
            len(example.get("action_tensor", [])) != config.predict_horizon
            for example in reference["examples"]
        ):
            raise ValueError("TRAIN action count must equal the fixed LIVE prediction horizon")
    if reference and (
        config.demo_cameras == CAMERAS
        or config.demo_frame0_cameras == CAMERAS
        or (config.image_profile, config.image_detail) != ("thumbnail_jpeg", "low")
    ):
        c = config
        archive_encoding = reference.get("prompt_image_encoding")
        # Bundles store the individual native source JPEGs; the triptych is
        # composed only for presentation. Reuse those verified source bytes
        # for separate views without rewriting the immutable TRAIN bundle.
        separate_bundle_views = (
            bundle
            and c.image_profile == "native_jpeg"
            and c.image_layout == "separate"
            and archive_encoding == image_encoding("native_jpeg", c.image_detail, "triptych")
        )
        if (
            archive_encoding != image_encoding(c.image_profile, c.image_detail, c.image_layout)
            and not separate_bundle_views
        ):
            raise ValueError("TRAIN source images must match the requested encoding contract")
        observations = [
            example
            for demo in demos
            for example in demo["examples"]
            + ([demo["terminal_observation"]] if demo.get("terminal_observation") else [])
        ]
        for example in observations:
            available = set(example.get("prompt_images", {}))
            cameras = (
                config.demo_frame0_cameras
                if example["frame"] == 0 and config.demo_frame0_cameras
                else config.demo_cameras
            )
            if not set(cameras).issubset(available) or not available.issubset(CAMERAS):
                raise ValueError("TRAIN example requires the selected prompt camera images")
            if example["head_image"] != example["prompt_images"]["cam_head"]:
                raise ValueError("TRAIN head calibration image differs from prompt head image")
    live_calibration = None
    if config.include_head_calibration:
        from robouse_rsi.context.assembly.camera_prompt import (
            calibration_content,
            calibration_conventions,
        )

        system_parts.append(calibration_conventions()["text"])
        context = head_calibration
        if not context or context.get("source") != "TEST_RUNTIME":
            raise ValueError("Head calibration requires live TEST_RUNTIME camera context")
        initial = context["initial_sample"]
        if (
            step != 0
            or initial["step"] != 0
            or initial["state"] != observation["state"]
            or initial["head"] != context["head_reference"]
        ):
            raise ValueError("Head calibration must match the initial live observation")
        head = context["head_reference"]
        live_image = observation["images"]["cam_head"]
        if image_size(live_image) != (head["shape"][1], head["shape"][0]):
            raise ValueError("Native live head image differs from calibrated resolution")
        live_calibration = calibration_content(
            head,
            prompt_image(live_image, image_encoding(config.image_profile)),
            "TEST_RUNTIME",
            context["camera_source"],
            image_profile=config.image_profile,
            image_layout=config.image_layout,
        )
        for demo, report in zip(demos, reports):
            if (
                not report
                or not report.get("passed")
                or report.get("source_sha256") != demo["sha256"]
                or report.get("profile", {}).get("frame") != "environment_origin"
                or report.get("profile", {}).get("train_camera_convention") != "camera_to_world_usd"
                or demo["examples"][0]["frame"] != 0
            ):
                raise ValueError("Head calibration requires a checked frame-zero TRAIN reference")
            train_calibrations.append(
                calibration_content(
                    report["head_reference"],
                    demo["examples"][0]["head_image"],
                    "TRAIN",
                    "Source HDF5 calibration; camera-to-world USD convention and environment origin supplied by the explicit TRAIN geometry profile. Historical writer calibration is not independently certified.",
                    image_profile=config.image_profile,
                    image_layout=config.image_layout,
                )
            )
    shared_train_calibration = bool(
        bundle
        and train_calibrations
        and all(item == train_calibrations[0] for item in train_calibrations)
    )
    if train_calibrations:
        if not bundle or shared_train_calibration:
            value = json.loads(train_calibrations[0]["text"])
            value["applies_to"] = "all TRAIN episodes"
            prefix.append(
                {
                    "type": "input_text",
                    "text": json.dumps(value, ensure_ascii=False, separators=(",", ":")),
                }
            )
        else:
            for demo, block in zip(demos, train_calibrations):
                value = json.loads(block["text"])
                source_id = hashlib.sha256(demo["sha256"].encode()).hexdigest()[:16]
                value["applies_to_call_id_prefix"] = f"train_{source_id}_"
                prefix.append(
                    {
                        "type": "input_text",
                        "text": json.dumps(value, ensure_ascii=False, separators=(",", ":")),
                    }
                )
    # Rebuild from the base, never append to a previous episode's system prompt.
    prompt = "\n\n".join(system_parts)
    tool_demo = bool(reference)
    if tool_demo:
        if not bundle and reference.get("variant") != "train_action_chunks_world_ee_delta_v1":
            raise ValueError("Tool-call few-shot requires action chunk labels")
        if config.action_space != reference["action_space"] or reference["delta_frame"] != "world":
            raise ValueError("TRAIN action space differs from online action space")
        if reference["frequency"] != 25:
            raise ValueError("TRAIN action rate differs from online action rate")
        options = {
            "cameras": config.demo_cameras,
            "frame0_cameras": config.demo_frame0_cameras,
            "image_profile": config.image_profile,
            "image_detail": config.image_detail,
            "image_layout": config.image_layout,
            "include_result_observations": config.train_result_observations,
        }
        prepare_options = {
            key: options[key] for key in ("cameras", "image_profile", "include_result_observations")
        }
        options.pop("include_result_observations")
        if bundle:
            messages = []
            for index, (demo, report) in enumerate(zip(demos, reports)):
                header = deepcopy(prefix) if index == 0 else []
                if index and config.train_result_observations:
                    messages.append(
                        omitted_interval("TRAIN", None, None, reason="episode_boundary")
                    )
                messages.extend(
                    tool_reference_messages(
                        prepare_tool_reference(demo, convert_tensor, report, **prepare_options),
                        header,
                        include_end_marker=False,
                        **options,
                    )
                )
            messages.append(
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "input_text",
                            "text": "END OF FIXED TASK REFERENCE. Subsequent observations belong to the active episode.",
                        }
                    ],
                }
            )
        else:
            messages = tool_reference_messages(
                prepare_tool_reference(
                    reference,
                    convert_tensor,
                    checks,
                    **prepare_options,
                ),
                prefix,
                **options,
            )
    if not tool_demo:
        messages = [{"role": "user", "content": prefix}]
    if live_calibration is not None:
        # Keep runtime matrices at the TRAIN/LIVE boundary, before the first
        # LIVE observation, and outside the rolling observation history.
        messages.append({"role": "user", "content": [live_calibration]})
    return prompt, messages, checks
