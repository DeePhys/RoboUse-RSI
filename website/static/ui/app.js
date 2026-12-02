async function loadEpisode(manifest) {
  const response = await fetch(manifest);
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  const episode = await response.json();
  episode.video = new URL(episode.video, manifest).href;
  episode.frames = episode.frameSteps.map(step => ({
    step,
    files: episode.cameras.map(camera => {
      const filename = String(step).padStart(3, "0") + "-" + camera.key + "." + episode.frameExt;
      return new URL(episode.frameDir + "/" + filename, manifest).href;
    }),
  }));
  return episode;
}

async function startReplay() {
  const catalog = new URL(document.body.dataset.catalog, document.baseURI);
  const response = await fetch(catalog);
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  const paths = await response.json();
  const runs = await Promise.all(paths.map(path => loadEpisode(new URL(path, catalog))));
  const $ = (id) => document.getElementById(id);
  const esc = (s) =>
    String(s ?? "").replace(/[&<>"]/g, (c) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;"
    })[c]);

  const framePrefix = "";

  const ICONS = {
    orchestration: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 6h11M9 12h11M9 18h11M4 6l1 1 2-2M4 12l1 1 2-2M4 18l1 1 2-2"/></svg>',
    context: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/></svg>',
    execution: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 21h8M9 21v-4l-3-5 5-6 5 3M16 9l3-2M16 9l2 4"/><circle cx="11" cy="6" r="1.5"/></svg>',
    evaluation: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l8 3v6c0 4.5-3.4 8-8 9-4.6-1-8-4.5-8-9V6z"/><path d="m8.5 12 2.5 2.5 4.5-5"/></svg>',
    learning: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m3 18 6-6 4 4 8-9M15 7h6v6"/></svg>',
    check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="m9 12 2 2 4-4"/></svg>',
    cross: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="m15 9-6 6M9 9l6 6"/></svg>',
  };

  // Layout coordinates inside 360x226 diagram container (percentages)
  const FW_NODES = [{
    key: "orchestration",
    label: "Agent",
    sub: "Plan · Decide",
    left: 1.67,
    top: 15.93,
    width: 27.78,
    height: 33.63
  }, {
    key: "execution",
    label: "Execution",
    sub: "Act · Observe",
    left: 36.11,
    top: 15.93,
    width: 27.78,
    height: 33.63
  }, {
    key: "evaluation",
    label: "Evaluation",
    sub: "Verify · Assess",
    left: 70.56,
    top: 15.93,
    width: 27.78,
    height: 33.63
  }, {
    key: "context",
    label: "Context",
    sub: "Memory · Skill",
    left: 1.67,
    top: 62.83,
    width: 27.78,
    height: 33.63
  }, {
    key: "learning",
    label: "Learning",
    sub: "Update · Refine",
    left: 70.56,
    top: 62.83,
    width: 27.78,
    height: 33.63
  }, ];

  const PHASE_ORDER = ["orchestration", "execution", "evaluation", "learning", "context"];
  const ROLE_LABEL = {
    orchestration: "Agent",
    context: "Context",
    execution: "Execution",
    evaluation: "Evaluation",
    learning: "Learning",
  };

  const FW_GRAPH = {
    orchestration: ["execution"],
    execution: ["evaluation"],
    evaluation: ["orchestration", "learning"],
    learning: ["context"],
    context: ["orchestration"],
  };

  // Shortest directed path of edge keys ("from|to") between two Framework roles
  function findDirectedEdgePath(fromRole, toRole) {
    if (!fromRole || !toRole || fromRole === toRole) return new Set();
    const queue = [
      [fromRole, []]
    ];
    const visited = new Set([fromRole]);
    while (queue.length) {
      const [node, path] = queue.shift();
      for (const next of FW_GRAPH[node] || []) {
        const nextPath = [...path, `${node}|${next}`];
        if (next === toRole) return new Set(nextPath);
        if (!visited.has(next)) {
          visited.add(next);
          queue.push([next, nextPath]);
        }
      }
    }
    return new Set();
  }

  const ZH_TASKS = {
    "align-blocks": "Use a ruler to push three blocks into a line without lifting them and return to the initial pose",
    "scissors-pickup": "Pick up the mint-green scissors and lift by 10 cm (Pi0.5 + GPT supervision)",
  };

  const SHORT_NAMES = {
    "align-blocks": "align_blocks",
    "scissors-pickup": "general_pickup",
  };

  // State
  let currentRun = null;
  let cursor = 0;
  let playing = false;
  let playTimer = null;
  let outcomeFilter = "all";
  let benchmarkFilter = "all";
  let methodFilter = "all";
  let taskFilter = "all";
  let searchQuery = "";
  let eventFilter = "all";
  let camMode = "triple"; // "triple" | "head"

  // Parse HH:MM:SS into seconds
  function parseClock(str) {
    if (!str) return 0;
    const parts = str.split(":").map(Number);
    return (parts[0] || 0) * 3600 + (parts[1] || 0) * 60 + (parts[2] || 0);
  }

  // Format relative seconds into MM:SS.s
  function fmtRel(sec) {
    const s = Math.max(0, sec);
    const m = Math.floor(s / 60);
    const rem = s - m * 60;
    return `${String(m).padStart(2, "0")}:${rem < 10 ? "0" : ""}${rem.toFixed(1)}`;
  }

  function fmtDur(sec) {
    const s = Math.max(0, Math.round(sec));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
  }

  function pad3(n) {
    return String(n ?? 0).padStart(3, "0");
  }

  // Precompute normalized relative times for each run
  for (const r of runs) {
    const t0 = r.events.length ? parseClock(r.events[0].time) : 0;
    r._shortName = r.shortName || SHORT_NAMES[r.id] || r.title;
    r._taskName = r.taskName || r._shortName;
    r._zhTask = r.zhTask || ZH_TASKS[r.id] || r.task;
    r._llmCount = r.events.filter((e) => e.lane === "llm").length;
    r._policyCount = r.events.filter((e) => e.lane === "policy").length;
    r._displaySteps = r.reportedSteps || r.maxStep;
    r.events.forEach((ev, idx) => {
      const rawDiff = parseClock(ev.time) - t0;
      ev._relSec = rawDiff >= 0 ? rawDiff : idx * 1.5;
      ev._relLabel = fmtRel(ev._relSec);
    });
    r._totalSec = r.events.length ? r.events[r.events.length - 1]._relSec : 0;
    r._thumb = r.frames.length ?
      `${framePrefix}${r.frames[Math.min(Math.floor(r.frames.length * 0.55), r.frames.length - 1)].files[1]}` :
      "";
  }

  function frameFor(run, step) {
    let best = run.frames[0];
    for (const f of run.frames) {
      if (f.step <= step) best = f;
    }
    return best;
  }

  /* ---------------- Trajectory Sidebar (Benchmark / Method / Task) ---------------- */
  function populateFacetSelects() {
    const unique = (arr) => [...new Set(arr.filter(Boolean))];
    const fill = (el, values, allLabel, cur) => {
      if (!el) return "all";
      const opts = [
        `<option value="all">${allLabel}</option>`,
        ...values.map((v) => `<option value="${esc(v)}">${esc(v)}</option>`),
      ];
      el.innerHTML = opts.join("");
      const next = values.includes(cur) ? cur : "all";
      el.value = next;
      return next;
    };

    const benches = unique(runs.map((r) => r.benchmark));
    benchmarkFilter = fill($("filter-benchmark"), benches, "All Benchmarks", benchmarkFilter);

    const benchRuns = runs.filter((r) => benchmarkFilter === "all" || r.benchmark === benchmarkFilter);
    const methods = unique(benchRuns.map((r) => r.method));
    methodFilter = fill($("filter-method"), methods, "All Methods", methodFilter);

    const methodRuns = benchRuns.filter((r) => methodFilter === "all" || r.method === methodFilter);
    const tasks = unique(methodRuns.map((r) => r._taskName));
    taskFilter = fill($("filter-task"), tasks, "All Tasks", taskFilter);
  }

  function renderTrajList() {
    const q = searchQuery.trim().toLowerCase();
    const filtered = runs.filter((r) => {
      if (benchmarkFilter !== "all" && r.benchmark !== benchmarkFilter) return false;
      if (methodFilter !== "all" && r.method !== methodFilter) return false;
      if (taskFilter !== "all" && r._taskName !== taskFilter) return false;
      if (outcomeFilter !== "all" && r.outcome.tone !== outcomeFilter) return false;
      if (!q) return true;
      return (
        r._shortName.toLowerCase().includes(q) ||
        r._taskName.toLowerCase().includes(q) ||
        r.title.toLowerCase().includes(q) ||
        r.method.toLowerCase().includes(q) ||
        r.benchmark.toLowerCase().includes(q) ||
        r.task.toLowerCase().includes(q) ||
        r._zhTask.toLowerCase().includes(q)
      );
    });

    $("traj-count").textContent = String(filtered.length);

    if (!filtered.length) {
      $("traj-list").innerHTML = '<div class="empty-state">No matching trajectories found</div>';
      return;
    }

    // Group by Benchmark -> (Method + Task)
    const byBench = new Map();
    for (const r of filtered) {
      if (!byBench.has(r.benchmark)) byBench.set(r.benchmark, new Map());
      const subKey = `${r.method}|||${r._taskName}`;
      const subMap = byBench.get(r.benchmark);
      if (!subMap.has(subKey)) subMap.set(subKey, []);
      subMap.get(subKey).push(r);
    }

    const html = [];
    for (const [bench, subMap] of byBench.entries()) {
      const benchTotal = [...subMap.values()].reduce((a, list) => a + list.length, 0);
      const subHtml = [];
      for (const [subKey, list] of subMap.entries()) {
        const [method, taskName] = subKey.split("|||");
        const cards = list
          .map((r) => {
            const isActive = currentRun && r.id === currentRun.id;
            const ok = r.outcome.tone === "ok";
            return `
              <button type="button" class="traj-card ${isActive ? "active" : ""}" data-run-id="${esc(r.id)}" role="option" aria-selected="${isActive}">
                <div class="traj-thumb">
                  <img src="${esc(r._thumb)}" alt="${esc(r._shortName)}" loading="lazy">
                  <span class="traj-thumb-play" aria-hidden="true">
                    <svg viewBox="0 0 24 24" fill="currentColor"><path d="M7 5v14l12-7z"/></svg>
                  </span>
                </div>
                <div class="traj-info">
                  <div>
                    <div class="traj-name">${esc(r._shortName)}</div>
                    <div class="traj-sub">${esc(r.title)}</div>
                  </div>
                  <div class="traj-meta-row">
                    <span class="status-pill ${ok ? "ok" : "bad"}">
                      ${ok ? ICONS.check : ICONS.cross}
                      ${ok ? "Success" : "Failed"}
                    </span>
                    <span class="traj-dur mono">${r._displaySteps} steps</span>
                  </div>
                </div>
              </button>
            `;
          })
          .join("");
        subHtml.push(`
          <div class="group-method-head">
            <span class="group-method-pill">${esc(method)}</span>
            <span class="group-task-label" title="${esc(taskName)}">${esc(taskName)}</span>
          </div>
          ${cards}
        `);
      }
      html.push(`
        <div class="traj-group">
          <div class="group-bench-head">
            <span class="group-bench-tag"><i class="group-bench-dot"></i>${esc(bench)}</span>
            <span class="mono" style="color:var(--text-3);font-size:11px;">${benchTotal}</span>
          </div>
          ${subHtml.join("")}
        </div>
      `);
    }

    $("traj-list").innerHTML = html.join("");
  }

  /* ---------------- Framework Diagram ---------------- */
  function buildFrameworkNodes() {
    $("fw-nodes").innerHTML = FW_NODES.map((n) => {
      const roleState = currentRun.roles[n.key]?.state || "disabled";
      const isDisabled = roleState === "disabled";
      const titleTip = currentRun.roles[n.key]?.note || n.label;
      return `
        <button
          type="button"
          class="fw-node ${isDisabled ? "disabled" : ""}"
          data-role="${n.key}"
          title="${esc(titleTip)}"
          style="left:${n.left}%; top:${n.top}%; width:${n.width}%; height:${n.height}%;"
        >
          ${ICONS[n.key]}
          <span class="fw-node-text">
            <span class="fw-node-title">${n.label}</span>
            <span class="fw-node-sub">${n.sub}</span>
          </span>
        </button>
      `;
    }).join("");
  }

  function buildPhaseBar() {
    $("phase-bar").innerHTML = PHASE_ORDER.map((role) => {
      const enabled = currentRun.roles[role]?.state !== "disabled";
      return `
        <button
          type="button"
          class="phase-seg"
          data-phase="${role}"
          ${enabled ? "" : "disabled"}
          title="${esc(currentRun.roles[role]?.note || ROLE_LABEL[role])}"
        >${ROLE_LABEL[role]}</button>
      `;
    }).join("");
  }

  /* ---------------- Event Timeline ---------------- */
  function buildEventTimeline() {
    const hasPolicy = currentRun._policyCount > 0;
    const policyBtn = document.querySelector('[data-ev-filter="policy"]');
    if (policyBtn) policyBtn.hidden = !hasPolicy;
    if (!hasPolicy && eventFilter === "policy") {
      eventFilter = "all";
      document.querySelectorAll("[data-ev-filter]").forEach((b) => {
        b.classList.toggle("active", b.dataset.evFilter === "all");
      });
    }

    const items = currentRun.events.filter((ev) => {
      if (eventFilter === "llm") return ev.lane === "llm";
      if (eventFilter === "policy") return ev.lane === "policy";
      return true;
    });

    $("event-timeline").innerHTML = items
      .map(
        (ev) => `
          <li class="ev-item" data-ev-idx="${ev.index}" title="${esc(ev.title)}">
            <span class="ev-dot" aria-hidden="true"></span>
            <span class="ev-time">S${pad3(ev.step)}</span>
            <span class="ev-name">${esc(ev.title)}</span>
          </li>
        `
      )
      .join("");
  }

  /* ---------------- Update UI for Current Cursor ---------------- */
  function updateView() {
    if (!currentRun) return;
    const ev = currentRun.events[cursor];
    const total = currentRun.events.length;
    const role = ev.role;
    const roleLabel = ROLE_LABEL[role] || role;

    // 1. Update camera frames
    const fr = frameFor(currentRun, ev.step);
    if (fr) {
      $("stage-main-img").src = `${framePrefix}${fr.files[1]}`;
      $("cam-img-0").src = `${framePrefix}${fr.files[0]}`;
      $("cam-img-1").src = `${framePrefix}${fr.files[1]}`;
      $("cam-img-2").src = `${framePrefix}${fr.files[2]}`;
    }

    // 2. Stage badges
    $("stage-env-badge").textContent = currentRun.benchmark;
    $("stage-step-badge").textContent = `STEP ${pad3(ev.step)} / ${pad3(currentRun.maxStep)}`;
    $("stage-phase-icon").innerHTML = ICONS[role] || "";
    $("stage-phase-text").textContent = roleLabel;

    // 3. Phase bar highlight
    document.querySelectorAll(".phase-seg").forEach((seg) => {
      seg.classList.toggle("active", seg.dataset.phase === role);
    });

    // 4. Scrubber & readouts
    const scrubber = $("scrubber");
    scrubber.max = String(Math.max(0, total - 1));
    scrubber.value = String(cursor);
    const pct = total > 1 ? (cursor / (total - 1)) * 100 : 0;
    scrubber.style.setProperty("--pct", `${pct}%`);

    $("time-readout").textContent = `${ev._relLabel} / ${fmtRel(currentRun._totalSec)}${currentRun.timeBase === "simulation" ? " sim" : ""}`;
    $("subline-phase").textContent = ev.stage ? `${roleLabel} · ${ev.stage}` : roleLabel;
    $("pos-current").textContent = String(cursor + 1);
    $("pos-total").textContent = String(total);

    // 5. Framework diagram highlight
    $("fw-time-pill").textContent = `Step ${pad3(ev.step)}`;
    if ($("fw-note-role")) $("fw-note-role").textContent = roleLabel;
    if ($("fw-role-note")) $("fw-role-note").textContent = currentRun.roles[role]?.note || "—";
    // Find the most recent prior event with a different role to highlight prev stage + full directed arrow path
    let prevDiffRole = null;
    for (let i = cursor - 1; i >= 0; i--) {
      if (currentRun.events[i].role !== role) {
        prevDiffRole = currentRun.events[i].role;
        break;
      }
    }
    document.querySelectorAll(".fw-node").forEach((node) => {
      const r = node.dataset.role;
      node.classList.toggle("active", r === role);
      node.classList.toggle("prev-stage", Boolean(prevDiffRole && r === prevDiffRole && prevDiffRole !== role));
    });
    const activeEdges = findDirectedEdgePath(prevDiffRole, role);
    document.querySelectorAll(".fw-edge").forEach((edge) => {
      edge.classList.toggle("active", activeEdges.has(edge.dataset.edge));
    });

    // 6. Stage events timeline highlight & smooth scroll into view
    let activeLi = null;
    document.querySelectorAll(".ev-item").forEach((li) => {
      const idx = Number(li.dataset.evIdx);
      const isCur = idx === cursor;
      li.classList.toggle("active", isCur);
      if (isCur) activeLi = li;
    });
    if (activeLi) {
      const container = activeLi.closest(".ev-list") || activeLi.parentElement;
      if (container && container.scrollHeight > container.clientHeight) {
        const itemTop = activeLi.offsetTop;
        const itemBottom = itemTop + activeLi.offsetHeight;
        if (itemTop < container.scrollTop) {
          container.scrollTop = itemTop;
        } else if (itemBottom > container.scrollTop + container.clientHeight) {
          container.scrollTop = itemBottom - container.clientHeight;
        }
      }
    }

    // 7. Full LLM / Policy / Execution Payload Inspector
    renderInlinePayload(ev, roleLabel);

    // 8. Right Sidebar Live Dashboard
    updateDashboard(ev);

    // If detail drawer is open, keep it synced
    if ($("detail-dialog").open) {
      renderDetailDrawer(cursor);
    }
  }

  function renderKvHtml(fields) {
    if (!fields) return "";
    return `<div class="p-kv">${Object.entries(fields)
      .map(
        ([k, v]) =>
          `<span class="p-kv-item"><span class="p-kv-k">${esc(k)}:</span><span class="p-kv-v">${esc(
            typeof v === "string" ? v : JSON.stringify(v)
          )}</span></span>`
      )
      .join("")}</div>`;
  }

  function renderInlinePayload(ev, roleLabel) {
    const laneLabel = ev.lane === "llm" ? "LLM" : ev.lane === "policy" ? "POLICY" : roleLabel.toUpperCase();
    $("ce-lane-badge").textContent = laneLabel;
    $("ce-title").textContent = ev.title;

    const pill = $("ce-status-pill");
    if (ev.op === "result") {
      const ok = currentRun.outcome.tone === "ok";
      pill.className = `status-pill ${ok ? "ok" : "bad"}`;
      pill.innerHTML = `${ok ? ICONS.check : ICONS.cross} ${ok ? "Success" : "Failed"}`;
    } else if (ev.output?.fields?.escalate) {
      pill.className = "status-pill bad";
      pill.innerHTML = `${ICONS.cross} Risk ${ev.output.fields.risk} · Escalate`;
    } else if (ev.lane === "llm") {
      pill.className = "status-pill ok";
      pill.innerHTML = `${ICONS.check} ${esc(ev.agentRole || "LLM")}`;
    } else if (ev.lane === "policy") {
      pill.className = "status-pill ok";
      pill.innerHTML = `${ICONS.check} ${esc(ev.agentRole || "Policy")}`;
    } else {
      pill.className = "status-pill ok";
      pill.innerHTML = `${ICONS.check} ${esc(ev.op || "OK")}`;
    }

    const chips = [{
        text: `Step ${pad3(ev.step)}`
      },
      ev.stage ? {
        text: `${roleLabel}: ${ev.stage}`
      } : null, {
        text: ev.time
      },
      ev.model ? {
        text: ev.model
      } : null,
      ev.effort ? {
        text: `effort: ${ev.effort}`
      } : null,
      ev.duration != null ? {
        text: `${ev.duration}s`
      } : null,
      ev.tokens ? {
        text: `in ${ev.tokens.input.toLocaleString()} / out ${ev.tokens.output.toLocaleString()}${
              ev.tokens.reasoning ? ` (reason ${ev.tokens.reasoning})` : ""
            }`,
      } :
      null,
      ev.reported ? {
        text: "reported",
        reported: true
      } : null,
    ].filter(Boolean);

    $("ce-meta-chips").innerHTML = chips
      .map((c) => `<span class="p-chip ${c.reported ? "reported" : ""}">${esc(c.text)}</span>`)
      .join("");

    const blocks = [];

    if (ev.output) {
      const noteHtml = ev.output.note ? `<div class="p-note">${esc(ev.output.note)}</div>` : "";
      const exactHtml = ev.output.exact ? `<div class="p-exact">★ ${esc(ev.output.exact)}</div>` : "";
      blocks.push(`
        <div class="p-block">
          <div class="p-block-head">
            <span>Output</span>
            ${ev.output.from ? `<span class="p-block-target">← ${esc(ev.output.from)}</span>` : ""}
          </div>
          <p class="p-summary">${esc(ev.output.summary)}</p>
          ${noteHtml}
          ${exactHtml}
          ${renderKvHtml(ev.output.fields)}
        </div>
      `);

      if (ev.output.rows) {
        const matrixText = ev.output.rows
          .map(
            (row, i) =>
            `r${String(i + 1).padStart(2, "0")}: [${row.map((v) => String(v).padStart(7)).join(", ")}]`
          )
          .join("\n");
        blocks.push(`
          <div class="p-block">
            <div class="p-block-head">
              <span>Action Output Matrix</span>
              <span class="p-block-target">${ev.output.rows.length} × ${ev.output.rows[0]?.length || 14}</span>
            </div>
            <pre class="p-code">${esc(matrixText)}</pre>
          </div>
        `);
      }

      if (ev.output.plan) {
        blocks.push(`
          <div class="p-block">
            <div class="p-block-head">
              <span>Repair Plan</span>
              <span class="p-block-target">${ev.output.plan.length} ops</span>
            </div>
            <pre class="p-code">${esc(JSON.stringify(ev.output.plan, null, 2))}</pre>
          </div>
        `);
      }

      if (ev.output.receipt) {
        blocks.push(`
          <div class="p-block">
            <div class="p-block-head">
              <span>Execution Receipt</span>
              <span class="p-block-target">RoboDojo</span>
            </div>
            <pre class="p-code">${esc(JSON.stringify(ev.output.receipt, null, 2))}</pre>
          </div>
        `);
      }
    }

    if (ev.input) {
      blocks.push(`
        <div class="p-block">
          <div class="p-block-head">
            <span>Input</span>
            ${ev.input.to ? `<span class="p-block-target">→ ${esc(ev.input.to)}</span>` : ""}
          </div>
          <p class="p-summary">${esc(ev.input.summary)}</p>
          ${renderKvHtml(ev.input.fields)}
        </div>
      `);
    }

    $("ce-payload-body").innerHTML = blocks.join("");
  }

  function updateDashboard(ev) {
    const slice = currentRun.events.slice(0, cursor + 1);
    const pct = currentRun.maxStep > 0 ? Math.min(100, Math.round((ev.step / currentRun.maxStep) * 100)) : 0;

    $("dash-progress-pct").textContent = `${pct}%`;
    $("kpi-step").textContent = `${ev.step} / ${currentRun.maxStep}`;
    $("kpi-step-bar").style.width = `${pct}%`;

    const llmSoFar = slice.filter((e) => e.lane === "llm");
    const allLlm = currentRun.events.filter((e) => e.lane === "llm");
    const sumTok = (list) =>
      list.reduce(
        (acc, e) => {
          const t = e.tokens || {};
          acc.input += t.input || 0;
          acc.cached += t.cached || 0;
          acc.output += t.output || 0;
          acc.reasoning += t.reasoning || 0;
          return acc;
        }, {
          input: 0,
          cached: 0,
          output: 0,
          reasoning: 0
        }
      );
    const fmtTok = (n) => {
      if (!n) return "0";
      if (n >= 1000000) return `${(n / 1000000).toFixed(2)}M`;
      if (n >= 1000) return `${(n / 1000).toFixed(1)}k`;
      return String(n);
    };

    const tokCur = sumTok(llmSoFar);
    const tokAll = sumTok(allLlm);
    const curTotal = tokCur.input + tokCur.output;
    const runTotal = tokAll.input + tokAll.output;

    const avgDur = llmSoFar.length ?
      (llmSoFar.reduce((acc, e) => acc + (e.duration || 0), 0) / llmSoFar.length).toFixed(1) :
      "0.0";
    $("kpi-llm").textContent = `${llmSoFar.length} / ${currentRun._llmCount}`;
    $("kpi-llm-sub").textContent = llmSoFar.some(call => call.duration != null) ? `Avg ${avgDur}s` : "—";

    // Update dedicated Token Consumption card
    $("tok-total").textContent = fmtTok(curTotal);
    $("tok-run-total").textContent = `/ ${fmtTok(runTotal)}`;
    $("tok-in").textContent = fmtTok(tokCur.input);
    $("tok-cache").textContent = fmtTok(tokCur.cached);
    $("tok-out").textContent = fmtTok(tokCur.output);
    $("tok-reason").textContent = fmtTok(tokCur.reasoning);

    const denom = Math.max(1, curTotal);
    const uncachedIn = Math.max(0, tokCur.input - tokCur.cached);
    const nonReasonOut = Math.max(0, tokCur.output - tokCur.reasoning);
    $("tok-bar-in").style.width = `${(uncachedIn / denom) * 100}%`;
    $("tok-bar-cache").style.width = `${(tokCur.cached / denom) * 100}%`;
    $("tok-bar-out").style.width = `${(nonReasonOut / denom) * 100}%`;
    $("tok-bar-reason").style.width = `${(tokCur.reasoning / denom) * 100}%`;

    const avgTok = llmSoFar.length ? Math.round(curTotal / llmSoFar.length) : 0;
    const cacheRate = tokCur.input > 0 ? ((tokCur.cached / tokCur.input) * 100).toFixed(1) : "0.0";
    $("tok-avg").textContent = llmSoFar.length ? `Avg/Turn ${fmtTok(avgTok)}` : "Avg/Turn —";
    $("tok-cache-rate").textContent = `Cache Hit ${cacheRate}%`;

    const hasRisk = currentRun.events.some((e) => e.op === "screen");
    const fourthEl = $("kpi-fourth");
    fourthEl.className = "kpi-val mono";

    if (hasRisk) {
      const polSoFar = slice.filter((e) => e.lane === "policy").length;
      const repairs = slice.filter((e) => e.op === "execute_repair").length;
      $("kpi-third-label").textContent = "Policy Windows";
      $("kpi-third").textContent = `${polSoFar} / ${currentRun._policyCount}`;
      $("kpi-third-sub").textContent = `${repairs} local repairs`;

      const riskEvents = slice.filter((e) => e.op === "screen" && e.output?.fields?.risk != null);
      const lastRisk = riskEvents.length ? riskEvents[riskEvents.length - 1].output.fields.risk : 0;
      const escalations = riskEvents.filter((e) => e.output.fields.escalate).length;
      $("kpi-fourth-label").textContent = "Live Risk Score";
      fourthEl.textContent = riskEvents.length ? `${lastRisk} / 10` : "—";
      if (lastRisk >= 7) fourthEl.classList.add("warn");
      else if (riskEvents.length) fourthEl.classList.add("ok");
      $("kpi-fourth-sub").textContent = `${escalations} escalations`;

      renderRiskChart(slice);
    } else {
      const operations = [
        ["execute_batch", "Execution Batches"],
        ["cell", "Code Cells"],
        ["tool_call", "Tool Requests"],
      ];
      const operation = operations.find(([op]) => currentRun.events.some(event => event.op === op));
      const count = events => events.filter(event => event.op === operation?.[0]).length;
      $("kpi-third-label").textContent = operation?.[1] || "Execution Events";
      $("kpi-third").textContent = `${count(slice)} / ${count(currentRun.events)}`;
      $("kpi-third-sub").textContent = "Recorded in timeline";
      $("kpi-fourth-label").textContent = "Benchmark Verdict";
      const scored = slice.some(event => event.op === "result");
      fourthEl.textContent = scored ? currentRun.outcome.label : "—";
      if (scored) fourthEl.classList.add(currentRun.outcome.tone === "ok" ? "ok" : "warn");
      $("kpi-fourth-sub").textContent = scored ? "Final evaluation" : "At episode end";

      renderLatencyChart(slice);
    }

    // Module call distribution
    $("dist-total").textContent = `${slice.length} / ${currentRun.events.length} events`;
    const counts = Object.fromEntries(PHASE_ORDER.map((r) => [r, 0]));
    for (const item of slice) {
      if (counts[item.role] != null) counts[item.role] += 1;
    }
    const maxCount = Math.max(1, ...Object.values(counts));
    $("role-dist").innerHTML = PHASE_ORDER.map((r) => {
      const c = counts[r];
      const disabled = currentRun.roles[r]?.state === "disabled";
      const w = Math.round((c / maxCount) * 100);
      return `
        <div class="dist-row">
          <span class="dist-name">${ROLE_LABEL[r]}</span>
          <span class="dist-track"><i class="dist-fill ${disabled ? "muted" : ""}" style="width:${w}%"></i></span>
          <span class="dist-count">${c}</span>
        </div>
      `;
    }).join("");
  }

  function renderRiskChart(slice) {
    const allScreens = currentRun.events.filter((e) => e.op === "screen" && e.output?.fields?.risk != null);
    const curScreens = slice.filter((e) => e.op === "screen" && e.output?.fields?.risk != null);
    $("chart-title").textContent = "Risk Screening Trend (Risk 0–10)";
    $("chart-meta").textContent = "Escalate ≥ 7";

    const W = 320,
      H = 62,
      padX = 8,
      padY = 8;
    const n = Math.max(1, allScreens.length - 1);
    const xAt = (i) => padX + (i / n) * (W - padX * 2);
    const yAt = (v) => H - padY - (v / 10) * (H - padY * 2);

    const threshY = yAt(7).toFixed(1);
    const bgPts = allScreens.map((e, i) => `${xAt(i).toFixed(1)},${yAt(e.output.fields.risk).toFixed(1)}`).join(" ");
    const curPts = curScreens.map((e, i) => `${xAt(i).toFixed(1)},${yAt(e.output.fields.risk).toFixed(1)}`);
    const lastIdx = curScreens.length - 1;
    const lastVal = lastIdx >= 0 ? curScreens[lastIdx].output.fields.risk : 0;

    const areaD =
      curPts.length > 1 ?
      `M ${curPts[0]} L ${curPts.slice(1).join(" L ")} L ${xAt(lastIdx).toFixed(1)},${H - padY} L ${xAt(0).toFixed(1)},${H - padY} Z` :
      "";

    $("dash-chart").innerHTML = `
      <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
        <line x1="${padX}" y1="${threshY}" x2="${W - padX}" y2="${threshY}" stroke="#ef4444" stroke-opacity="0.45" stroke-dasharray="4 3" stroke-width="1"/>
        <polyline points="${bgPts}" fill="none" stroke="var(--border-strong)" stroke-width="1.4" stroke-opacity="0.65"/>
        ${areaD ? `<path d="${areaD}" fill="var(--accent)" fill-opacity="0.14"/>` : ""}
        ${curPts.length > 1 ? `<polyline points="${curPts.join(" ")}" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>` : ""}
        ${
          lastIdx >= 0
            ? `<circle cx="${xAt(lastIdx).toFixed(1)}" cy="${yAt(lastVal).toFixed(1)}" r="3.5" fill="${lastVal >= 7 ? "#ef4444" : "var(--accent)"}" stroke="var(--surface)" stroke-width="1.5"/>`
            : ""
        }
      </svg>
    `;
  }

  function renderLatencyChart(slice) {
    const allLlm = currentRun.events.filter((e) => e.lane === "llm");
    const curCount = slice.filter((e) => e.lane === "llm").length;
    $("chart-title").textContent = "LLM Decision Latency (s)";
    $("chart-meta").textContent = `${curCount} / ${allLlm.length} rounds`;

    const W = 320,
      H = 62,
      padX = 6,
      padY = 6;
    const maxD = Math.max(1, ...allLlm.map((e) => e.duration || 1));
    const slot = (W - padX * 2) / Math.max(1, allLlm.length);
    const barW = Math.max(6, slot - 5);

    const bars = allLlm
      .map((e, i) => {
        const h = Math.max(4, ((e.duration || 1) / maxD) * (H - padY * 2));
        const x = padX + i * slot + (slot - barW) / 2;
        const y = H - padY - h;
        const reached = i < curCount;
        const isCurrent = i === curCount - 1;
        const fill = isCurrent ? "var(--accent)" : reached ? "var(--accent-mid)" : "var(--border-strong)";
        return `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${h.toFixed(1)}" rx="2.5" fill="${fill}" opacity="${reached ? 1 : 0.45}"><title>Round ${i + 1}: ${e.duration}s</title></rect>`;
      })
      .join("");

    $("dash-chart").innerHTML = `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">${bars}</svg>`;
  }

  /* ---------------- Select Run ---------------- */
  function selectRun(run) {
    stopPlay();
    currentRun = run;
    cursor = 0;

    const url = new URL(location.href);
    url.searchParams.set("recording", run.id);
    history.replaceState(null, "", url);
    run.cameras.forEach((camera, i) => {
      const image = $("cam-img-" + i);
      image.alt = camera.label;
      image.nextElementSibling.textContent = camera.label;
    });
    $("stage-main-img").alt = run.cameras[1].label;
    eventFilter = "all";
    document.querySelectorAll("[data-ev-filter]").forEach(button => {
      button.classList.toggle("active", button.dataset.evFilter === "all");
    });
    document.querySelector(".token-card").hidden = !run.events.some(event => event.tokens);
    document.querySelector(".chart-card").hidden = !run.events.some(event =>
      event.op === "screen" || (event.lane === "llm" && event.duration != null)
    );

    // Header breadcrumbs & viewer info
    $("crumb-env").textContent = run.benchmark;
    $("crumb-method").textContent = run.method;
    $("crumb-title").textContent = run._shortName;

    $("viewer-title").textContent = run._shortName;
    $("viewer-desc").textContent = run._zhTask;
    $("viewer-desc").title = run.task;

    // Right sidebar metadata
    $("meta-task").textContent = run._shortName;
    $("meta-env").textContent = `${run.benchmark} · ${run.method}`;
    $("meta-duration").textContent = `${run._displaySteps} steps · ${fmtDur(run._totalSec)}${run.timeBase === "simulation" ? " sim" : ""}`;

    const ok = run.outcome.tone === "ok";
    $("meta-result").innerHTML = `
      <span class="status-pill ${ok ? "ok" : "bad"}">
        ${ok ? ICONS.check : ICONS.cross}
        ${esc(run.outcome.label)}
      </span>
    `;

    // Bottom status bar
    $("status-traj").textContent = run._shortName;

    // Preload video metadata
    $("video-dialog-title").textContent = `${run._shortName} · Three-Camera Video`;
    $("video-dialog-note").textContent = run.videoNote || "";
    $("modal-video").src = run.video;

    // Preload frames gently
    for (const f of run.frames) {
      const img = new Image();
      img.src = `${framePrefix}${f.files[1]}`;
    }

    renderTrajList();
    buildPhaseBar();
    buildFrameworkNodes();
    buildEventTimeline();
    updateView();
  }

  /* ---------------- Playback Controls ---------------- */
  function syncPlayButtons() {
    $("icon-play").hidden = playing;
    $("icon-pause").hidden = !playing;
  }

  function stopPlay() {
    playing = false;
    if (playTimer) {
      clearTimeout(playTimer);
      playTimer = null;
    }
    syncPlayButtons();
  }

  function stepNext() {
    if (!currentRun) return;
    if (cursor < currentRun.events.length - 1) {
      cursor += 1;
      updateView();
    } else {
      stopPlay();
    }
  }

  function scheduleNext() {
    if (!playing || !currentRun) return;
    const speed = Number($("speed-select").value) || 1;
    const ev = currentRun.events[cursor];
    const baseMs = ev.lane === "llm" ? 950 : 620;
    const delay = Math.max(160, Math.round(baseMs / speed));
    playTimer = setTimeout(() => {
      if (!playing) return;
      if (cursor >= currentRun.events.length - 1) {
        stopPlay();
        return;
      }
      cursor += 1;
      updateView();
      scheduleNext();
    }, delay);
  }

  function togglePlay() {
    if (!currentRun) return;
    if (playing) {
      stopPlay();
    } else {
      if (cursor >= currentRun.events.length - 1) {
        cursor = 0;
        updateView();
      }
      playing = true;
      syncPlayButtons();
      scheduleNext();
    }
  }

  /* ---------------- Detail Drawer ---------------- */
  function renderDetailDrawer(idx) {
    const ev = currentRun.events[idx];
    if (!ev) return;
    $("detail-kicker").textContent = `${ROLE_LABEL[ev.role] || ev.role} · ${ev.lane.toUpperCase()} · #${idx + 1}`;
    $("detail-title").textContent = ev.title;

    const chips = [
      `Step ${pad3(ev.step)}`,
      `Time ${ev.time}`,
      ev.op ? `op: ${ev.op}` : null,
      ev.model ? `model: ${ev.model}` : null,
      ev.effort ? `effort: ${ev.effort}` : null,
      ev.duration ? `duration: ${ev.duration}s` : null,
      ev.reported ? "reported" : null,
    ].filter(Boolean);

    $("detail-meta").innerHTML = chips.map((c) => `<span class="meta-chip">${esc(c)}</span>`).join("");

    const blocks = [];

    if (ev.input) {
      const fieldsHtml = ev.input.fields ?
        `<dl class="detail-kv">${Object.entries(ev.input.fields)
            .map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(JSON.stringify(v))}</dd>`)
            .join("")}</dl>` :
        "";
      blocks.push(`
        <div class="detail-block">
          <h3>Input ${ev.input.to ? `→ ${esc(ev.input.to)}` : ""}</h3>
          <p style="margin:0 0 8px;">${esc(ev.input.summary)}</p>
          ${fieldsHtml}
        </div>
      `);
    }

    if (ev.output) {
      const fieldsHtml = ev.output.fields ?
        `<dl class="detail-kv">${Object.entries(ev.output.fields)
            .map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(JSON.stringify(v))}</dd>`)
            .join("")}</dl>` :
        "";
      const noteHtml = ev.output.note ? `<p style="margin:8px 0 0;color:var(--text-2);">${esc(ev.output.note)}</p>` : "";
      const exactHtml = ev.output.exact ?
        `<p style="margin:6px 0 0;color:var(--accent);font-size:12px;">★ ${esc(ev.output.exact)}</p>` :
        "";
      blocks.push(`
        <div class="detail-block">
          <h3>Output ${ev.output.from ? `← ${esc(ev.output.from)}` : ""}</h3>
          <p style="margin:0 0 8px;">${esc(ev.output.summary)}</p>
          ${fieldsHtml}
          ${noteHtml}
          ${exactHtml}
        </div>
      `);

      if (ev.output.receipt) {
        blocks.push(`
          <div class="detail-block">
            <h3>Execution Receipt</h3>
            <pre class="code-block">${esc(JSON.stringify(ev.output.receipt, null, 2))}</pre>
          </div>
        `);
      }

      if (ev.output.plan) {
        blocks.push(`
          <div class="detail-block">
            <h3>Repair Plan</h3>
            <pre class="code-block">${esc(JSON.stringify(ev.output.plan, null, 2))}</pre>
          </div>
        `);
      }

      if (ev.output.rows) {
        const preview = ev.output.rows
          .map((row, i) => `r${String(i + 1).padStart(2, "0")}: [${row.map((v) => String(v).padStart(7)).join(", ")}]`)
          .join("\n");
        blocks.push(`
          <div class="detail-block">
            <h3>Action Matrix (${ev.output.rows.length} × ${ev.output.rows[0]?.length || 14})</h3>
            <pre class="code-block">${esc(preview)}</pre>
          </div>
        `);
      }
    }

    $("detail-body").innerHTML = blocks.join("");
  }

  function openDetail() {
    renderDetailDrawer(cursor);
    $("detail-dialog").showModal();
  }

  /* ---------------- Camera Mode ---------------- */
  function setCamMode(mode) {
    camMode = mode;
    $("stage-single").hidden = mode !== "head";
    $("stage-triple").hidden = mode !== "triple";
    document.querySelectorAll("[data-cam-mode]").forEach((b) => {
      b.classList.toggle("active", b.dataset.camMode === mode);
    });
  }

  /* ---------------- Theme Toggle ---------------- */
  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    $("theme-icon-sun").hidden = theme === "dark";
    $("theme-icon-moon").hidden = theme !== "dark";
    try {
      localStorage.setItem("robouse-ui-theme", theme);
    } catch {}
  }

  /* ---------------- Event Listeners ---------------- */
  $("traj-search").addEventListener("input", (e) => {
    searchQuery = e.target.value;
    renderTrajList();
  });

  $("filter-benchmark")?.addEventListener("change", (e) => {
    benchmarkFilter = e.target.value;
    populateFacetSelects();
    renderTrajList();
  });

  $("filter-method")?.addEventListener("change", (e) => {
    methodFilter = e.target.value;
    populateFacetSelects();
    renderTrajList();
  });

  $("filter-task")?.addEventListener("change", (e) => {
    taskFilter = e.target.value;
    renderTrajList();
  });

  $("traj-filters").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-outcome]");
    if (!btn) return;
    outcomeFilter = btn.dataset.outcome;
    document.querySelectorAll("#traj-filters .filter-pill").forEach((b) => {
      b.classList.toggle("active", b === btn);
    });
    renderTrajList();
  });

  $("traj-list").addEventListener("click", (e) => {
    const card = e.target.closest("[data-run-id]");
    if (!card) return;
    const target = runs.find((r) => r.id === card.dataset.runId);
    if (target && target !== currentRun) selectRun(target);
  });

  document.querySelector(".cam-mode-switch").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-cam-mode]");
    if (btn) setCamMode(btn.dataset.camMode);
  });

  $("phase-bar").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-phase]");
    if (!btn || btn.disabled || !currentRun) return;
    const role = btn.dataset.phase;
    stopPlay();
    // Jump to next event with this role after cursor, wrapping around
    const nextIdx = currentRun.events.findIndex((ev, i) => i > cursor && ev.role === role);
    const fallbackIdx = currentRun.events.findIndex((ev) => ev.role === role);
    const target = nextIdx !== -1 ? nextIdx : fallbackIdx;
    if (target !== -1) {
      cursor = target;
      updateView();
    }
  });

  $("fw-nodes").addEventListener("click", (e) => {
    const node = e.target.closest("[data-role]");
    if (!node || !currentRun) return;
    const role = node.dataset.role;
    if (node.classList.contains("disabled")) return;
    stopPlay();
    const nextIdx = currentRun.events.findIndex((ev, i) => i > cursor && ev.role === role);
    const fallbackIdx = currentRun.events.findIndex((ev) => ev.role === role);
    const target = nextIdx !== -1 ? nextIdx : fallbackIdx;
    if (target !== -1) {
      cursor = target;
      updateView();
    }
  });

  $("btn-play").addEventListener("click", togglePlay);
  $("btn-prev").addEventListener("click", () => {
    stopPlay();
    if (cursor > 0) {
      cursor -= 1;
      updateView();
    }
  });
  $("btn-next").addEventListener("click", () => {
    stopPlay();
    stepNext();
  });

  $("scrubber").addEventListener("input", (e) => {
    stopPlay();
    cursor = Number(e.target.value) || 0;
    updateView();
  });

  $("event-filters").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-ev-filter]");
    if (!btn) return;
    eventFilter = btn.dataset.evFilter;
    document.querySelectorAll("[data-ev-filter]").forEach((b) => {
      b.classList.toggle("active", b === btn);
    });
    buildEventTimeline();
    updateView();
  });

  $("event-timeline").addEventListener("click", (e) => {
    const li = e.target.closest("[data-ev-idx]");
    if (!li) return;
    stopPlay();
    cursor = Number(li.dataset.evIdx);
    updateView();
  });

  $("btn-open-detail").addEventListener("click", openDetail);
  $("detail-prev").addEventListener("click", () => {
    if (cursor > 0) {
      stopPlay();
      cursor -= 1;
      updateView();
    }
  });
  $("detail-next").addEventListener("click", () => {
    if (currentRun && cursor < currentRun.events.length - 1) {
      stopPlay();
      cursor += 1;
      updateView();
    }
  });

  // Lightbox for images
  function openImageModal(src, title) {
    $("lightbox-img").src = src;
    $("image-dialog-title").textContent = title;
    $("image-dialog").showModal();
  }

  $("stage-single").addEventListener("click", () => {
    openImageModal($("stage-main-img").src, `${currentRun._shortName} · ${currentRun.cameras[1].label} · Frame ${pad3(frameFor(currentRun, currentRun.events[cursor].step).step)}`);
  });

  $("stage-triple").addEventListener("click", (e) => {
    const tile = e.target.closest(".cam-tile");
    if (!tile) return;
    const img = tile.querySelector("img");
    const cap = tile.querySelector("figcaption")?.textContent || "Camera";
    openImageModal(img.src, `${currentRun._shortName} · ${cap} · Frame ${pad3(frameFor(currentRun, currentRun.events[cursor].step).step)}`);
  });

  $("btn-expand").addEventListener("click", () => {
    openImageModal($("stage-main-img").src, `${currentRun._shortName} · ${currentRun.cameras[1].label} · Frame ${pad3(frameFor(currentRun, currentRun.events[cursor].step).step)}`);
  });

  $("open-video-btn").addEventListener("click", () => {
    stopPlay();
    $("video-dialog").showModal();
  });

  // Close dialogs
  document.querySelectorAll(".close-dialog").forEach((btn) => {
    btn.addEventListener("click", () => {
      const dlg = btn.closest("dialog");
      if (dlg) {
        if (dlg.id === "video-dialog") $("modal-video").pause();
        dlg.close();
      }
    });
  });

  document.querySelectorAll("dialog").forEach((dlg) => {
    dlg.addEventListener("click", (e) => {
      if (e.target === dlg) {
        if (dlg.id === "video-dialog") $("modal-video").pause();
        dlg.close();
      }
    });
  });

  // Demo popover
  $("demo-btn").addEventListener("click", (e) => {
    e.stopPropagation();
    const pop = $("demo-popover");
    const open = pop.hidden;
    pop.hidden = !open;
    $("demo-btn").setAttribute("aria-expanded", String(open));
  });
  document.addEventListener("click", (e) => {
    if (!$("demo-popover").hidden && !e.target.closest("#demo-popover") && !e.target.closest("#demo-btn")) {
      $("demo-popover").hidden = true;
      $("demo-btn").setAttribute("aria-expanded", "false");
    }
  });

  // Theme toggle
  $("theme-toggle").addEventListener("click", () => {
    const cur = document.documentElement.getAttribute("data-theme") || "light";
    applyTheme(cur === "dark" ? "light" : "dark");
  });

  // Keyboard shortcuts
  document.addEventListener("keydown", (e) => {
    if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT" || e.target.tagName === "TEXTAREA") return;
    if (e.key === " ") {
      e.preventDefault();
      togglePlay();
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      stopPlay();
      if (cursor > 0) {
        cursor -= 1;
        updateView();
      }
    } else if (e.key === "ArrowRight") {
      e.preventDefault();
      stopPlay();
      stepNext();
    } else if (e.key === "Enter" && !$("detail-dialog").open) {
      e.preventDefault();
      openDetail();
    }
  });

  // Init
  let savedTheme = "light";
  try {
    savedTheme = localStorage.getItem("robouse-ui-theme") || "light";
  } catch {}
  applyTheme(savedTheme);

  if (runs.length) {
    populateFacetSelects();
    const requested = new URLSearchParams(location.search).get("recording");
    selectRun(runs.find(run => run.id === requested) || runs[0]);
  }
}

startReplay().catch(error => {
  document.getElementById("traj-list").textContent = "Could not load the demo recording · " + error.message;
});
