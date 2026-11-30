"""Wire a blocking perception delegate to the existing segmentation/geometry tools."""

from uuid import uuid4

from robouse_rsi.core.decisions import Capability, ToolCall, ToolOutcome
from robouse_rsi.orchestration.agents.perception import PerceptionAgent
from robouse_rsi.utils.io.json import atomic_json
from robouse_rsi.utils.serialization import plain


def register_perception(tools, services, robot, state, root, settings):
    specialist = PerceptionAgent(
        services.role(settings["role"]),
        **({"instructions": settings["instructions"]} if "instructions" in settings else {}),
    )
    sequence = 0

    def invoke(arguments, context):
        nonlocal sequence
        sequence += 1
        directory = root / f"perception-{sequence:05d}"
        measurements = []
        for index, query in enumerate(arguments["queries"]):
            call = ToolCall(uuid4().hex, "segment", query)
            _, handler = tools.resolve(call)
            result = handler(query, context)
            item = {
                "query_id": f"p{sequence}-q{index}",
                "query": query,
                "status": result.status,
                "result": result.data,
            }
            geometry = settings.get("geometry_tool")
            if geometry and result.data.get("found"):
                row, col = result.data["centroid_rc"]
                args = {"row": row, "col": col, "camera": result.data["camera"]}
                call = ToolCall(uuid4().hex, geometry, args)
                spec, handler = tools.resolve(call)
                if spec.effect != "read":
                    raise ValueError("Perception geometry must be read-only")
                item["geometry"] = handler(args, context).data
            measurements.append(item)
        summary = specialist.summarize(robot.observe(), measurements, directory=str(directory))
        for item in measurements:
            item["result"] = {k: v for k, v in item["result"].items() if k != "observation"}
        result = {
            "source_step": robot.observe().step,
            "measurements": measurements,
            "summary": summary,
        }
        directory.mkdir(parents=True, exist_ok=True)
        atomic_json(directory / "result.json", plain(result))
        state.fact(
            "perception",
            result,
            "Recorded SAM3/geometry delegate measurements",
            result["source_step"],
        )
        if services.recorder is not None:
            services.recorder.event("runtime", "plan.perception", data=result)
        return ToolOutcome("completed", data=result)

    segment = next(s for s in tools.specifications() if s.name == "segment")
    tools.register(
        Capability(
            settings.get("tool_name", "perception.inspect"),
            "Delegate actual segmentation and spatial summarization in a separate context.",
            {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "queries": {
                        "type": "array",
                        "minItems": 1,
                        "maxItems": 4,
                        "items": dict(segment.parameters),
                    }
                },
                "required": ["queries"],
            },
        ),
        invoke,
    )
