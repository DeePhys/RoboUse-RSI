import numpy as np

from robouse_rsi.core.decisions import Capability, ToolOutcome
from robouse_rsi.core.recording import record_evidence
from robouse_rsi.utils.validation.schema import object_schema


def register_segmentation(registry, client, observe, *, cameras, source=None):
    def segment(arguments, context):
        camera = arguments.get("camera", next(iter(cameras)))
        if source is None:
            frame = observe().images[cameras[camera]]
        else:
            frame = source.call(
                {"camera": cameras[camera], "step": arguments.get("step", -1)},
                operation="camera_frame",
            )["image"]
        query = {"image": frame, "min_score": arguments.get("min_score", 0.2)}
        if source is None:
            query["text_prompt"] = arguments["text_prompt"]
        elif arguments.get("point") is not None:
            if arguments.get("prompt"):
                raise ValueError("Provide text or a point, not both")
            query["point"] = arguments["point"]
        else:
            query["text_prompt"] = arguments.get("prompt", "")
        query["return_mask"] = True
        result = client.call(query, operation="segment")
        if result.get("found"):
            mask = np.asarray(result.pop("mask"), dtype=bool)
            if source is not None:
                result.update(
                    source.call(
                        {
                            "camera": cameras[camera],
                            "step": arguments.get("step", -1),
                            "mask": mask,
                        },
                        operation="back_project_mask",
                    )
                )
            overlay = np.asarray(frame).copy()
            overlay[mask] = (
                overlay[mask].astype(float) * 0.55 + np.array([0, 255, 0]) * 0.45
            ).astype(np.uint8)
            result["observation"] = {
                "instruction": query.get("text_prompt", "point prompt"),
                "step": observe().step,
                "robot_state": {},
                "images": {"segment_overlay.png": overlay},
            }
            record_evidence(
                "runtime",
                "perception.segmentation",
                camera=camera,
                prompt=query.get("text_prompt", "point prompt"),
                mask=mask,
                observation=result["observation"],
            )
        return ToolOutcome("completed", data={"camera": camera, **result})

    if source is None:
        description = "Segment a target by text. Use centroid_rc [row,col] immediately with calibrated depth in the same camera."
        prompt_properties = {"text_prompt": {"type": "string", "minLength": 1}}
        required = ("text_prompt",)
    else:
        description = (
            "Segment by text or pixel; return a mask overlay and calibrated median world_xyz."
        )
        prompt_properties = {
            "prompt": {"type": "string"},
            "point": {
                "type": "array",
                "minItems": 2,
                "maxItems": 2,
                "items": {"type": "integer", "minimum": 0},
            },
            "step": {"type": "integer", "minimum": -1},
        }
        required = ()

    registry.register(
        Capability(
            "segment",
            description,
            object_schema(
                {
                    **prompt_properties,
                    "camera": {"type": "string", "enum": list(cameras)},
                    "min_score": {"type": "number", "minimum": 0, "maximum": 1},
                },
                required,
            ),
        ),
        segment,
    )
