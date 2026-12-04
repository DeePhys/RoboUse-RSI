"use strict";
(() => {
  const panel = document.getElementById("experiment-launch");
  const choice = document.getElementById("experiment-choice");
  const start = document.getElementById("experiment-start");
  const cancel = document.getElementById("experiment-cancel");
  const status = document.getElementById("experiment-status");
  async function refresh() {
    try {
      const response = await fetch("/api/experiments");
      if (!response.ok) return;
      const data = await response.json();
      if (!data) return;
      panel.hidden = false;
      if (!choice.options.length) {
        for (const item of data.experiments) {
          const option = document.createElement("option");
          option.value = item.id;
          option.textContent = `${item.label} (${item.timeout_seconds}s limit)`;
          choice.append(option);
        }
        const mode = document.getElementById("interface-mode");
        if (mode) mode.textContent = "Local workspace · Experiment launcher enabled";
      }
      const job = data.job;
      const active = job && ["starting", "running", "cancelling"].includes(job.status);
      start.disabled = !!active || !choice.options.length;
      choice.disabled = !!active;
      cancel.disabled = !job || job.status !== "running";
      if (job) {
        const endTime = job.finished_at || Date.now() / 1000;
        const elapsedSeconds = Math.round(endTime - job.started_at);
        status.textContent = `${job.id} · ${job.status} · ${elapsedSeconds}s / ${job.timeout_seconds}s elapsed`;
      } else {
        status.textContent = "Ready. Launched runs and saved records will appear in the experiment list.";
      }
    } catch (_) {
      /* The main dashboard reports connection failures. */
    }
  }
  async function send(action, body) {
    try {
      const response = await fetch(`/api/experiments/${action}`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json"
        },
        body: JSON.stringify(body)
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Launch failed");
      await refresh();
    } catch (error) {
      status.textContent = error.message;
    }
  }
  start.addEventListener("click", () => send("start", {
    id: choice.value
  }));
  cancel.addEventListener("click", () => send("cancel", {}));
  refresh();
  setInterval(refresh, 1000);
})();
