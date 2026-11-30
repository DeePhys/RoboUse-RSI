"""Read saved progress; never start an environment or request a model."""

from pathlib import Path

from robouse_rsi.evaluation.records.records import log_rows, run_directories


def run(batch):
    print("batch:", Path(batch).name)
    for directory in run_directories(batch):
        print("run:", directory.name)
        for filename in ("status.json", "result.json"):
            path = directory / filename
            if path.exists():
                print(filename, path.read_text()[:2500])
        if (directory / "manifest.json").exists():
            from robouse_rsi.evaluation.records.experiments import events

            rows = events(directory, live=True)
            print("recorded events:", len(rows), "last:", rows[-1]["event"] if rows else None)
            continue
        decisions = log_rows(directory, "decisions.jsonl", live=True)
        if decisions:
            last = decisions[-1]
            print(
                "decisions:",
                len(decisions),
                "last decision step:",
                last.get("step"),
                "note:",
                last.get("execution_note"),
            )
        requests = log_rows(directory, "codex_transport.jsonl", live=True)
        if requests:
            print(
                "requests completed:",
                sum(r.get("event") == "completed" for r in requests),
                "last:",
                requests[-1].get("event"),
                requests[-1].get("request"),
            )
        observations = log_rows(directory, "observations.jsonl", live=True)
        if observations:
            print(
                "last observation:",
                {
                    k: v
                    for k, v in observations[-1].items()
                    if k in ("step", "observation_step", "controller_event", "execution")
                },
            )
        if (directory / "server.log").exists():
            print("server tail:", (directory / "server.log").read_text()[-500:])
