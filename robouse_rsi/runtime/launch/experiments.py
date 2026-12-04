import json
import os
import signal
import subprocess
import threading
import time
from pathlib import Path

from robouse_rsi.utils.json_io import atomic_json


class ExperimentLauncher:
    def __init__(self, manifest):
        manifest = Path(manifest).resolve()
        data = json.loads(manifest.read_text(encoding="utf-8"))
        self.root = (manifest.parent / data["log_root"]).resolve()
        self.entries = {}
        for item in data["experiments"]:
            name = item["id"]
            if not name or name in self.entries:
                raise ValueError("Experiment IDs must be nonempty and unique")
            argv = item["argv"]
            timeout = item["timeout_seconds"]
            if (
                not isinstance(argv, list)
                or not argv
                or not all(isinstance(x, str) and x for x in argv)
                or type(timeout) not in (int, float)
                or not 0 < timeout <= 86400
            ):
                raise ValueError("Each experiment needs argv and a finite time budget")
            cwd = (manifest.parent / item["cwd"]).resolve()
            if not cwd.is_dir():
                raise ValueError(f"Missing experiment directory: {cwd}")
            self.entries[name] = {**item, "cwd": str(cwd)}
        self.lock = threading.Lock()
        self.process = None
        self.job = None
        self.closed = False
        self.worker = None
        self.root.mkdir(parents=True, exist_ok=True)

    def view(self):
        with self.lock:
            return {
                "experiments": [
                    {
                        "id": name,
                        "label": entry.get("label", name),
                        "timeout_seconds": entry["timeout_seconds"],
                    }
                    for name, entry in self.entries.items()
                ],
                "job": dict(self.job) if self.job else None,
            }

    def start(self, name):
        with self.lock:
            if self.closed:
                raise ValueError("Experiment launcher is closed")
            if name not in self.entries:
                raise ValueError("Unknown configured experiment")
            if self.job and self.job["status"] in {"starting", "running", "cancelling"}:
                raise ValueError("An experiment is already running")
            item = self.entries[name]
            self.job = {
                "id": name,
                "status": "starting",
                "started_at": time.time(),
                "timeout_seconds": item["timeout_seconds"],
            }
            self.worker = threading.Thread(target=self._run, args=(item,), daemon=True)
            self.worker.start()
            return dict(self.job)

    def _save(self):
        atomic_json(self.root / "latest-job.json", self.job)
        if self.job.get("log"):
            atomic_json(self.root / Path(self.job["log"]).with_suffix(".json"), self.job)

    def _run(self, item):
        stamp = time.time_ns()
        result = {}
        with self.lock:
            self.job["log"] = f"job-{stamp}.log"
        try:
            with (self.root / f"job-{stamp}.log").open("wb") as output:
                with self.lock:
                    if self.closed:
                        self.job["status"] = "cancelled"
                        return
                    self.process = subprocess.Popen(
                        item["argv"],
                        cwd=item["cwd"],
                        env={**os.environ, **item.get("env", {})},
                        stdout=output,
                        stderr=subprocess.STDOUT,
                        start_new_session=os.name != "nt",
                    )
                    self.job.update(status="running", pid=self.process.pid, log=f"job-{stamp}.log")
                    self._save()
                    process = self.process
                try:
                    code = process.wait(timeout=item["timeout_seconds"])
                    # The leader can exit before its model/simulator children.
                    # Release the owned group before publishing a final status
                    # or allowing another configured experiment to start.
                    self._stop(process)
                    with self.lock:
                        if self.job["status"] == "cancelling":
                            status = "cancelled"
                        elif code == 0:
                            status = "completed"
                        else:
                            status = "failed"
                        result.update(status=status, returncode=code)
                except subprocess.TimeoutExpired:
                    self._stop(process)
                    with self.lock:
                        result.update(status="timeout", returncode=process.returncode)
        except Exception as exc:
            with self.lock:
                result.update(status="failed", error=str(exc))
        finally:
            with self.lock:
                self.job.update(result, finished_at=time.time())
                self.process = None
                self._save()

    @staticmethod
    def _stop(process):
        if os.name == "nt":
            if process.poll() is not None:
                return
            process.terminate()
            try:
                process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            return
        try:
            if process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGINT)
                except ProcessLookupError:
                    pass
                try:
                    process.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            # Parent exit alone does not establish that the group stopped.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()

    def cancel(self):
        with self.lock:
            if self.process is None or self.process.poll() is not None:
                raise ValueError("No running experiment")
            self.job["status"] = "cancelling"
            process = self.process
        threading.Thread(target=self._stop, args=(process,), daemon=True).start()
        return self.view()

    def close(self):
        with self.lock:
            self.closed = True
            process, worker = self.process, self.worker
            if process and process.poll() is None:
                self.job["status"] = "cancelling"
        if process:
            self._stop(process)
        if worker:
            worker.join(timeout=35)
