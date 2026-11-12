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
          option.textContent = `${item.label}（总时限 ${item.timeout_seconds} 秒）`;
          choice.append(option);
        }
        const mode = document.getElementById("interface-mode");
        if (mode) mode.textContent = "本地 · 已启用预配置实验启动";
      }
      const job = data.job;
      const active = job && ["starting", "running", "cancelling"].includes(job.status);
      start.disabled = !!active || !choice.options.length;
      choice.disabled = !!active;
      cancel.disabled = !job || job.status !== "running";
      status.textContent = job ? `${job.id} · ${job.status} · 已用 ${Math.round(((job.finished_at || Date.now()/1000)-job.started_at))} 秒 / ${job.timeout_seconds} 秒` : "就绪。启动后可在实验列表查看过程与保存的数据。";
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
      if (!response.ok) throw new Error(result.error || "启动失败");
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
