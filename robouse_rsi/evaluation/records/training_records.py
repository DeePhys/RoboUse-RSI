"""Read training-first conversations and robot frames for analysis and the UI."""

from copy import deepcopy


def dialogue_events(document):
    meta = document["metadata"]
    target = document["training"]["target_message_index"]
    incoming = document["messages"][:target] if target is not None else document["messages"]
    request = {
        "messages": incoming,
        **{
            k: document[k]
            for k in ("tools", "tool_choice", "response_format", "text")
            if k in document
        },
    }
    output = document["messages"][target] if target is not None else None
    if output is not None:
        output = {"choices": [{"message": output}], "usage": meta.get("usage")}
    rows = []
    for header in meta["events"]:
        row = deepcopy(header)
        kind = row["event"]
        if kind == "call.started":
            data = {
                "operation": meta["operation"],
                "model": meta.get("model"),
                "input_ref": request,
            }
        elif kind == "request.submitted":
            data = {"body": request}
        elif kind == "response.received":
            data = {"body": output, "usage": meta.get("usage")}
        elif kind == "usage.reported":
            data = {"usage": meta.get("usage")}
        else:
            data = {
                "operation": meta["operation"],
                "output_ref": output,
                "duration_ms": meta.get("duration_ms"),
                "tool_call_ids": meta.get("tool_call_ids", []),
                "error_type": meta.get("error_type"),
            }
        row["data"] = data
        rows.append(row)
    return rows


def dataset_cell(root, reference):
    """Read a video/image or numeric feature without loading model libraries."""
    import pyarrow.parquet as pq

    from robouse_rsi.evaluation.records.dataset_paths import dataset_directory

    root = dataset_directory(root)
    directory = (root / reference["robot_ref"]).resolve()
    if not any(directory.is_relative_to(root / kind) for kind in ("robot", "robot_instruction")):
        raise ValueError("Robot dataset reference leaves its experiment")
    index = reference["frame"]
    if type(index) is not int or index < 0:
        raise ValueError("Invalid robot frame")
    feature = reference["feature"]
    from robouse_rsi.evaluation.records.robot_video import dataset_info, video_image

    info = dataset_info(directory)
    video = info["features"].get(feature, {}).get("dtype") == "video"
    columns = ["episode_index", "timestamp"] if video else [feature]
    for path in sorted((directory / "data").rglob("*.parquet")):
        if path.is_symlink() or not path.resolve().is_relative_to(directory):
            raise ValueError("Robot dataset shard leaves its dataset")
        table = pq.read_table(path, columns=columns, filters=[("index", "=", index)])
        if len(table):
            if len(table) != 1:
                raise ValueError("Duplicate robot frame index")
            if video:
                return video_image(directory, info, feature, table.to_pylist()[0])
            return table[feature][0].as_py()
    raise ValueError("Robot frame is missing")


def robot_events(document):
    rows = []
    for entry in document["frames"]:
        row = deepcopy(entry["event"])
        row["event"] = "robot.frame"
        ref = {"robot_ref": document["dataset"], "frame": entry["index"]}
        row["data"] = {
            "operation": "robot.frame",
            "step": entry.get("step", entry["index"]),
            "output_ref": {
                "state": {**ref, "feature": "observation.state"},
                "action": {**ref, "feature": "action"},
                "images": {
                    key: {**ref, "feature": f"observation.images.{key}"}
                    for key in document["cameras"]
                },
            },
        }
        rows.append(row)
    return rows
