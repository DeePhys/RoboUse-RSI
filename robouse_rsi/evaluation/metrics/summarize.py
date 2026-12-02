"""Aggregate saved ICL outcomes; do not infer missing model or task metadata."""

from robouse_rsi.evaluation.records.records import (
    log_rows,
    read_rows,
    run_directories,
    run_metadata,
)


def run(batch):
    """Collect actual experiment outcomes and copy finalized head videos for review."""
    import json
    import shutil
    from pathlib import Path

    b = Path(batch).resolve()

    results = []
    for i, run in enumerate(run_directories(b), 1):
        if (run / "manifest.json").exists():
            from robouse_rsi.evaluation.records.experiments import summary

            results.append(summary(run))
            continue
        info = {
            "episode": i,
            "run": str(run),
            **run_metadata(run),
        }
        for name in ("status", "result"):
            p = run / f"{name}.json"
            if p.exists():
                info[name] = json.loads(p.read_text())
        obs = log_rows(run, "observations.jsonl")
        info["executed_steps"] = max((r.get("step", 0) for r in obs), default=0)
        info["decisions"] = len(log_rows(run, "decisions.jsonl"))
        calls = [r for r in log_rows(run, "codex_transport.jsonl") if r["event"] == "completed"]
        info["completed_codex_requests"] = len(calls)
        info["tokens"] = {
            k: sum((r.get("usage") or {}).get(k, 0) for r in calls)
            for k in ("input_tokens", "output_tokens", "cached_input_tokens")
        }
        info["codex_seconds"] = sum(r.get("elapsed_s", 0) for r in calls)
        evalroots = [p for p in (b / "eval_result").rglob(run.name) if p.is_dir()]
        record = json.loads((run / "run.json").read_text())
        if not evalroots and record.get("results_root"):
            saved_root = Path(record["results_root"])
            evalroots = (
                [saved_root]
                if saved_root.name == run.name
                else [p for p in saved_root.rglob(run.name) if p.is_dir()]
            )
        if len(evalroots) > 1:
            raise ValueError(f"Ambiguous output for {run.name}")
        evalroot = evalroots[0] if evalroots else run / "missing-evaluation-output"
        checks = [r for p in evalroot.rglob("_ik_continuity.jsonl") for r in read_rows(p)]
        info["ik_rejections"] = sum(r.get("accepted") is False for r in checks)
        videos = [p for p in evalroot.rglob("*.mp4") if ".tmp." not in p.name]
        info["videos"] = [str(p) for p in videos]
        for p in videos:
            if "cam_head" in p.name:
                dest = b / f"episode-{i}-head.mp4"
                shutil.copy2(p, dest)
                info["head_video"] = str(dest)
                break
        results.append(info)
    (b / "summary.json").write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(results, indent=2, ensure_ascii=False))
