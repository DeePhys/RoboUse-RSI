# Adapted from RoboICL (MIT), commit 17b379a6deea33f71bd31e05bd60d1daf627acfb.
# See licenses/RoboICL-MIT.txt; runtime implementation is owned by OpenRSI.
import json
from dataclasses import dataclass
from pathlib import Path

from openrsi.config.image_profiles import image_encoding
from openrsi.integrations.benchmarks.observations.robodojo_schema import CAMERAS

DEFAULT_REQUEST_TIMEOUT_S = 600

ARM_WORKSPACE_GUIDANCE = (
    "Use the left arm in the robot's left workspace and the right arm in its right workspace. "
    "Do not cross the arms."
)
ARM_POSTURE_GUIDANCE = "Keep both arms in the selected elbow-up configuration and avoid downward elbow folding. Maintain configuration continuity throughout motion and leave a margin from full arm extension."
GRIPPER_GUIDANCE = (
    "Grippers use normalized opening targets: 0 fully closed, 1 fully open; keep 0 while holding. "
    "This is position control, not a force command. Reported gripper state is the previous "
    "command, not measured aperture or grasp success; judge retention from RGB."
)


@dataclass(frozen=True)
class DialogueConfig:
    predict_horizon: int = 24
    fixed_predict_horizon: bool = False
    execute_horizon: int = 24
    feedback_frames: int = 4
    include_endpoints: bool = True
    feedback_cameras: tuple = CAMERAS
    endpoint_cameras: tuple = ()
    max_turns: int | None = None
    action_space: str = "ee_delta"
    delta_frame: str = "world"
    max_translation_m: float = 0.02
    max_rotation_rad: float = 0.15
    max_joint_increment_rad: float = 0.15
    ik_continuity_guard: bool = False  # Shared launcher enables execution-side IK validation.
    max_output_tokens: int | None = None
    # Budget accounting only; this value is never sent as an API output limit.
    output_token_reservation: int = 16384
    reasoning_effort: str = "xhigh"
    max_total_tokens: int | None = None
    max_seconds: int | None = None
    max_context_text_bytes: int | None = None
    max_context_images: int | None = None
    max_context_wire_bytes: int | None = None
    max_context_reserved_tokens: int | None = None
    cache_mode: str = "implicit"
    rolling_history_cache: bool = False  # Persistent pruned-history cache frontiers.
    preserve_reasoning: bool = True
    # Exact LIVE instructions that may consume this reference despite using a
    # variant-specific caption. The launcher supplies these per task/variant;
    # an empty tuple preserves strict reference/LIVE instruction equality.
    reference_instruction_aliases: tuple = ()
    official_task_documentation_version: str = ""
    official_task_documentation_source: str = ""
    official_task_prompt: str = ""
    demo_message_format: str = "tool_calls"
    demo_cameras: tuple = ("cam_head",)
    demo_frame0_cameras: tuple = ()  # Optional camera override for the frame-zero TRAIN observation only.
    image_profile: str = "thumbnail_jpeg"
    image_detail: str = "low"
    image_layout: str = "separate"
    include_head_calibration: bool = (
        False  # Requires independently checked TRAIN/runtime calibration.
    )
    visual_history_batches: int = (
        0  # 0: append-only RGB; >0: recent live batches, fixed TRAIN unchanged.
    )
    max_transport_attempts: int = 1  # Opt-in retransmission may incur duplicate inference cost.
    # Paid repairs allowed at one observation. Exhaustion uses one observed-state
    # joint hold, so progress and total request cost remain bounded by step_lim.
    max_action_corrections: int = 0
    visual_history_prune_every: int = (
        1  # Batch removals to preserve append-only inputs between prunes.
    )
    request_timeout_s: int = DEFAULT_REQUEST_TIMEOUT_S
    reasoning_summary: str = "omit"
    train_result_observations: bool = False
    live_anchor_count: int = 0  # 0 retains the historical RGB-window implementation.
    live_anchor_interval: int = (
        210  # Fallback only when private environment duration is unavailable.
    )
    live_retain_latest: bool = False  # Reserve the final key slot for the latest complete chunk.

    def __post_init__(self):
        for field, low, high in (
            ("predict_horizon", 1, 64),
            ("execute_horizon", 1, 64),
            ("feedback_frames", 1, 8),
            ("max_turns", 1, 80),
            ("max_output_tokens", 256, 65536),
            ("output_token_reservation", 256, 65536),
            ("max_total_tokens", 1, 20000000),
            ("max_seconds", 1, 7200),
            ("max_context_text_bytes", 1024, 2048000),
            ("max_context_images", 3, 512),
            ("max_context_wire_bytes", 100000, 32000000),
            # Allow the maximum text cap plus the permitted images and output.
            ("max_context_reserved_tokens", 1024, 2048000 + 512 * 1024 + 65536),
            ("visual_history_batches", 0, 50),
            ("max_transport_attempts", 1, 3),
            ("max_action_corrections", 0, 3),
            ("visual_history_prune_every", 1, 10),
            ("request_timeout_s", 1, 900),
            ("live_anchor_count", 0, 50),
            ("live_anchor_interval", 1, 100000),
        ):
            value = getattr(self, field)
            if (
                field
                in (
                    "max_turns",
                    "max_total_tokens",
                    "max_seconds",
                    "max_context_text_bytes",
                    "max_context_images",
                    "max_context_wire_bytes",
                    "max_context_reserved_tokens",
                    "max_output_tokens",
                )
                and value is None
            ):
                continue
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"{field} must be an integer in [{low},{high}]")
        if self.reasoning_effort not in ("low", "medium", "high", "xhigh", "max"):
            raise ValueError("Unsupported reasoning_effort")
        if self.execute_horizon > self.predict_horizon:
            raise ValueError("Cannot execute more steps than predicted")
        if self.action_space not in ("ee_delta", "joint") or self.delta_frame != "world":
            raise ValueError(
                "Supported: world ee_delta, or absolute joint. No implicit frame conversion."
            )
        if self.cache_mode not in ("implicit", "omit"):
            raise ValueError("cache_mode must be implicit or omit for unsupported gateways")
        if self.demo_message_format != "tool_calls":
            raise ValueError("Only the formal tool-call dialogue policy is supported")
        image_encoding(self.image_profile, self.image_detail, image_layout=self.image_layout)
        if self.image_layout == "triptych" and (
            self.demo_message_format != "tool_calls"
            or self.demo_cameras != CAMERAS
            or self.feedback_cameras != CAMERAS
            or self.feedback_frames != 1
            or self.endpoint_cameras
            or self.demo_frame0_cameras not in ((), CAMERAS)
        ):
            raise ValueError(
                "Triptych requires all three cameras, tool-call demos, and one current observation per feedback"
            )
        if (self.image_profile, self.image_detail) != (
            "thumbnail_jpeg",
            "low",
        ) and self.demo_message_format != "tool_calls":
            raise ValueError("Non-default image settings require tool-call demonstrations")
        if (
            self.demo_cameras not in (("cam_head",), CAMERAS)
            or self.demo_cameras != ("cam_head",)
            and self.demo_message_format != "tool_calls"
        ):
            raise ValueError(
                "demo_cameras requires head-only or all three cameras in tool_calls format"
            )
        if (
            self.demo_frame0_cameras not in ((), ("cam_head",), CAMERAS)
            or self.demo_frame0_cameras
            and self.demo_message_format != "tool_calls"
        ):
            raise ValueError(
                "demo_frame0_cameras requires head-only or all three cameras in tool_calls format"
            )
        if self.reasoning_summary not in ("omit", "auto"):
            raise ValueError("reasoning_summary must be omit or auto")
        if self.train_result_observations and self.demo_message_format != "tool_calls":
            raise ValueError("TRAIN result observations require tool-call demonstrations")
        if self.live_anchor_count and (self.feedback_frames != 1 or self.endpoint_cameras):
            raise ValueError("Anchored history requires one current observation per feedback")
        if self.live_retain_latest and self.live_anchor_count < 2:
            raise ValueError(
                "Latest-chunk retention needs an initial fixed chunk and a rolling last slot"
            )
        if (
            not self.feedback_cameras
            or len(set(self.feedback_cameras)) != len(self.feedback_cameras)
            or any(c not in CAMERAS for c in self.feedback_cameras)
        ):
            raise ValueError("Invalid feedback camera selection")
        if len(set(self.endpoint_cameras)) != len(self.endpoint_cameras) or any(
            c not in CAMERAS for c in self.endpoint_cameras
        ):
            raise ValueError("Invalid endpoint camera selection")
        for field in ("max_translation_m", "max_rotation_rad", "max_joint_increment_rad"):
            value = getattr(self, field)
            if isinstance(value, bool) or not isinstance(value, (float, int)) or not 0 < value <= 1:
                raise ValueError(f"Invalid {field}")
        if any(
            type(value) is not bool
            for value in (
                self.include_endpoints,
                self.preserve_reasoning,
                self.rolling_history_cache,
                self.include_head_calibration,
                self.fixed_predict_horizon,
                self.train_result_observations,
                self.live_retain_latest,
                self.ik_continuity_guard,
            )
        ):
            raise ValueError("Boolean fields require boolean values")
        if (
            not isinstance(self.reference_instruction_aliases, tuple)
            or any(
                not isinstance(value, str) or not value
                for value in self.reference_instruction_aliases
            )
            or len(set(self.reference_instruction_aliases))
            != len(self.reference_instruction_aliases)
        ):
            raise ValueError("reference_instruction_aliases must contain unique nonempty strings")
        for field in (
            "official_task_documentation_version",
            "official_task_documentation_source",
            "official_task_prompt",
        ):
            if not isinstance(getattr(self, field), str):
                raise ValueError(f"{field} must be a string")
        if bool(self.official_task_prompt) != bool(self.official_task_documentation_version):
            raise ValueError("Official task prompt and documentation version must be set together")
        if bool(self.official_task_prompt) != bool(self.official_task_documentation_source):
            raise ValueError("Official task prompt and documentation source must be set together")


def load_config(path=None):
    raw = json.loads(Path(path).read_text(encoding="utf-8")) if path else {}
    for field in (
        "feedback_cameras",
        "endpoint_cameras",
        "demo_cameras",
        "demo_frame0_cameras",
        "reference_instruction_aliases",
    ):
        if field in raw:
            raw[field] = tuple(raw[field])
    return DialogueConfig(**raw)
