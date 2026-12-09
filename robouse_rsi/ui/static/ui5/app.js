(() => {
  let runs = [];
  let live;
  let selectedId;
  const $ = (id) => document.getElementById(id);
  const esc = (s) =>
    String(s ?? "").replace(/[&<>"]/g, (c) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;"
    })[c]);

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
  const ROLE_LABEL = Object.fromEntries(FW_NODES.map(node => [node.key, node.label]));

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

  // State
  let currentRun = null;
  let cursor = 0;
  let showOpeningFrame = true;
  let playing = false;
  let playTimer = null;
  let outcomeFilter = "all";
  let benchmarkFilter = "all";
  let methodFilter = "all";
  let taskFilter = "all";
  let searchQuery = "";
  let eventFilter = "all";
  let camMode = "triple"; // "triple" | "head"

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
    return n == null ? "—" : String(n).padStart(3, "0");
  }

  function tokenUsage(calls) {
    const totals = {
      input: 0,
      cached: 0,
      output: 0,
      reasoning: 0,
      reported: false
    };
    for (const call of calls) {
      const tokens = call.tokens;
      if (!tokens) continue;
      totals.reported = true;
      totals.input += tokens.input || 0;
      totals.cached += tokens.cached || 0;
      totals.output += tokens.output || 0;
      totals.reasoning += tokens.reasoning || 0;
    }
    return totals;
  }

  function prepare(run) {
    run._shortName = run.shortName || run.title;
    run._taskName = run.taskName || run._shortName;
    run._zhTask = run.zhTask || run.task;
    const llmCalls = run.events.filter(event => event.lane === "llm" && event.counted);
    run._llmCount = llmCalls.length;
    const usage = tokenUsage(llmCalls);
    run._totalTokens = usage.reported ? usage.input + usage.output : null;
    run._policyCount = run.events.filter(event => event.lane === "policy" && event.counted).length;
    run._displaySteps = run.reportedSteps ?? run.maxStep;
    run.events.forEach(event => {
      event._relSec = Math.max(0, (event.timestamp - run.events[0].timestamp) / 1000);
      event._relLabel = fmtRel(event._relSec);
    });
    run._totalSec = run.events.length ? run.events[run.events.length - 1]._relSec : 0;
  }

  function frameFor(run, sequence) {
    // A control event may contain both the before and after camera observations.
    if (showOpeningFrame && run.frames[0]?.sequence === sequence) return run.frames[0];
    return run.frames.findLast(f => f.sequence <= sequence);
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
            const isActive = r.id === selectedId;
            const ok = r.outcome.tone === "ok";
            const unknown = r.outcome.tone === "unknown";
            return `
              <button type="button" class="traj-card ${isActive ? "active" : ""}" data-run-id="${esc(r.id)}" role="option" aria-selected="${isActive}">
                <div class="traj-thumb">
                  ${r._thumb ? `<img src="${esc(r._thumb)}" alt="${esc(r._shortName)}" loading="lazy">` : ""}
                  <span class="traj-thumb-play" aria-hidden="true">
                    <svg viewBox="0 0 24 24" fill="currentColor"><path d="M7 5v14l12-7z"/></svg>
                  </span>
                </div>
                <div class="traj-info">
                  <div>
                    <div class="traj-name">${esc(r._shortName)}</div>
                    <div class="traj-sub">${esc(r.subtitle || r.title)}</div>
                  </div>
                  <div class="traj-meta-row">
                    <span class="status-pill ${esc(r.outcome.tone)}">
                      ${unknown ? "" : ok ? ICONS.check : ICONS.cross}
                      ${unknown ? "Unscored" : ok ? "Success" : "Failed"}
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

        >
          ${ICONS[n.key]}
          <span class="fw-node-text">
            <span class="fw-node-title">${n.label}</span>
            <span class="fw-node-sub">${n.sub}</span>
          </span>
        </button>
      `;
    }).join("");
    for (const [i, node] of Array.from($("fw-nodes").children).entries()) {
      const layout = FW_NODES[i];
      for (const key of ["left", "top", "width", "height"]) node.style[key] = layout[key] + "%";
    }
  }

  function buildPhaseBar() {
    $("phase-bar").innerHTML = PHASE_ORDER.map((role) => {
      const enabled = !!currentRun.roles[role] && currentRun.roles[role].state !== "disabled";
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
      .map((ev) => {
        const timeTag = Number.isFinite(ev.timestamp) ? ev._relLabel : (ev.time && ev.time !== "—" ? ev.time : `S${pad3(ev.step)}`);
        const tip = [
          ev.title,
          Number.isFinite(ev.timestamp) ? `${ev._relLabel} (${ev.time})` : ev.time,
          ev.step != null ? `Step ${pad3(ev.step)}` : null,
        ].filter(Boolean).join(" · ");
        return `
          <li class="ev-item" data-ev-idx="${ev.index}" title="${esc(tip)}">
            <span class="ev-dot" aria-hidden="true"></span>
            <span class="ev-time">${esc(timeTag)}</span>
            <span class="ev-name">${esc(ev.title)}</span>
          </li>
        `;
      })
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
    const fr = frameFor(currentRun, ev.sequence);
    const cameras = fr?.cameras || (fr?.files || []).map((src, i) => ({
      src,
      label: ["Left wrist", "Head", "Right wrist"][i]
    }));
    const main = cameras.find(c => /head|overview|front/i.test(c.label)) || cameras[0];
    const setImage = (img, camera) => {
      if (!camera) img.removeAttribute("src");
      else if (img.getAttribute("src") !== camera.src) img.src = camera.src;
    };
    setImage($("stage-main-img"), main);
    const tiles = $("stage-triple");
    while (tiles.children.length < cameras.length) tiles.append(tiles.firstElementChild.cloneNode(true));
    Array.from(tiles.children).forEach((tile, i) => {
      const camera = cameras[i];
      tile.hidden = !camera;
      const img = tile.querySelector("img");
      img.removeAttribute("id");
      setImage(img, camera);
      if (camera) {
        img.alt = camera.label;
        tile.querySelector("figcaption").textContent = camera.label;
      }
    });
    setCamMode(camMode, !!fr);

    // 2. Stage badges
    $("stage-env-badge").textContent = currentRun.benchmark;
    $("stage-step-badge").textContent = `STEP ${pad3(fr?.step ?? ev.step)} / ${pad3(currentRun.maxStep)}`;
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

    $("time-readout").textContent = `${ev._relLabel} / ${fmtRel(currentRun._totalSec)}`;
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

  function renderPromptExcerptsHtml(prompts) {
    if (!Array.isArray(prompts) || !prompts.length) return "";
    return `<div class="prompt-excerpts">${prompts
      .map(
        (p) => `
          <div class="prompt-excerpt">
            <div class="prompt-excerpt-label">${esc(p.label)}</div>
            <pre class="prompt-excerpt-body">${esc(p.text)}</pre>
          </div>
        `
      )
      .join("")}</div>`;
  }

  function renderInlinePayload(ev, roleLabel) {
    const laneLabel = ev.lane === "llm" ? "LLM" : ev.lane === "policy" ? "POLICY" : roleLabel.toUpperCase();
    $("ce-lane-badge").textContent = laneLabel;
    $("ce-title").textContent = ev.title;

    const pill = $("ce-status-pill");
    pill.className = "status-pill";
    pill.textContent = ev.status || ev.op;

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
        text: `in ${ev.tokens.input?.toLocaleString() ?? "—"} / out ${ev.tokens.output?.toLocaleString() ?? "—"}${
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
              <span class="p-block-target">${ev.output.rows.length} × ${ev.output.rows[0]?.length || 0}</span>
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
              <span class="p-block-target">${esc(currentRun.benchmark || "")}</span>
            </div>
            <pre class="p-code">${esc(JSON.stringify(ev.output.receipt, null, 2))}</pre>
          </div>
        `);
      }
    }

    if (ev.input) {
      const promptHtml = renderPromptExcerptsHtml(ev.input.prompts);
      const summaryHtml = !promptHtml && ev.input.summary ? `<p class="p-summary">${esc(ev.input.summary)}</p>` : "";
      blocks.push(`
        <div class="p-block">
          <div class="p-block-head">
            <span>Input</span>
            ${ev.input.to ? `<span class="p-block-target">→ ${esc(ev.input.to)}</span>` : ""}
          </div>
          ${summaryHtml}
          ${promptHtml}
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
    $("kpi-step-bar").style.width = `${pct}%`;

    const llmSoFar = slice.filter((e) => e.lane === "llm" && e.counted);
    const tokCur = tokenUsage(llmSoFar);
    const fmtTok = (n) => {
      if (!n) return "0";
      if (n >= 1000000) return `${(n / 1000000).toFixed(2)}M`;
      if (n >= 1000) return `${(n / 1000).toFixed(1)}k`;
      return String(n);
    };

    const curTotal = tokCur.input + tokCur.output;

    const avgDur = llmSoFar.length ?
      (llmSoFar.reduce((acc, e) => acc + (e.duration || 0), 0) / llmSoFar.length).toFixed(1) :
      "0.0";
    $("kpi-llm").textContent = `${llmSoFar.length} / ${currentRun._llmCount}`;
    $("kpi-llm-sub").textContent = `Avg ${avgDur}s`;

    // Update dedicated Token Consumption card
    $("tok-total").textContent = fmtTok(curTotal);
    $("tok-run-total").textContent = currentRun._totalTokens == null ?
      "No per-call usage recorded" : `/ ${fmtTok(currentRun._totalTokens)}`;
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

    const fourthEl = $("kpi-fourth");
    fourthEl.className = "kpi-val mono";

    const step = Number.isInteger(ev.step) ? ev.step : "—";
    $("kpi-step").textContent = `${step} / ${currentRun._displaySteps}`;
    $("kpi-third-label").textContent = "Policy calls";
    $("kpi-third").textContent = `${slice.filter(e => e.lane === "policy" && e.counted).length} / ${currentRun._policyCount}`;
    $("kpi-third-sub").textContent = "Completed policy calls";
    $("kpi-fourth-label").textContent = "Episode status";
    fourthEl.textContent = currentRun.status;
    $("kpi-fourth-sub").textContent = currentRun.outcome.label;
    if (!tokCur.reported) {
      for (const id of ["tok-total", "tok-in", "tok-cache", "tok-out", "tok-reason", "tok-avg", "tok-cache-rate"]) $(id).textContent = "—";
    }
    renderLatencyChart(slice);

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

  function renderLatencyChart(slice) {
    const allLlm = currentRun.events.filter((e) => e.lane === "llm" && e.counted);
    const curCount = slice.filter((e) => e.lane === "llm" && e.counted).length;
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
        if (!Number.isFinite(e.duration)) return "";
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
  function selectRun(run, keepPosition = false) {
    const previous = keepPosition && currentRun?.id === run.id ? currentRun.events[cursor]?.id : null;
    if (!previous) {
      stopPlay();
      showOpeningFrame = true;
    }
    selectedId = run.id;
    currentRun = run;
    const sessions = (run.sessions || []).filter(s => s.usage);
    const usage = $("session-usage");
    usage.hidden = !sessions.length;
    usage.querySelector("div").replaceChildren(...sessions.map(s => {
      const line = document.createElement("p");
      const u = s.usage;
      line.textContent = `${s.session_id} · Input ${u.input_tokens ?? "—"} · Cached ${u.cached_input_tokens ?? "—"} · Output ${u.output_tokens ?? "—"}`;
      return line;
    }));
    const firstFrame = run.frames[0];
    const index = showOpeningFrame && firstFrame ?
      run.events.findIndex(e => e.sequence === firstFrame.sequence) :
      run.events.findIndex(e => e.id === previous);
    cursor = Math.max(0, index);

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
    $("meta-duration").textContent = `${run.maxStep} steps · ${fmtDur(run._totalSec)}`;

    const ok = run.outcome.tone === "ok";
    $("meta-result").innerHTML = `
      <span class="status-pill ${esc(run.outcome.tone)}">
        ${run.outcome.tone === "unknown" ? "" : ok ? ICONS.check : ICONS.cross}
        ${esc(run.outcome.label)}
      </span>
    `;

    // Bottom status bar
    $("status-traj").textContent = run._shortName;

    // Preload video metadata
    $("video-dialog-title").textContent = `${run._shortName} · Triple-View Raw Video`;
    $("video-dialog-note").textContent = run.videoNote || "";
    $("open-video-btn").disabled = !run.video;
    if (run.video) $("modal-video").src = run.video;
    else $("modal-video").removeAttribute("src");
    setCamMode(camMode);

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

  function seek(index) {
    showOpeningFrame = false;
    cursor = index;
    updateView();
  }

  function stepNext() {
    if (!currentRun) return;
    if (cursor < currentRun.events.length - 1) {
      seek(cursor + 1);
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
      seek(cursor + 1);
      scheduleNext();
    }, delay);
  }

  function togglePlay() {
    if (!currentRun) return;
    if (playing) {
      stopPlay();
    } else {
      if (cursor >= currentRun.events.length - 1) {
        seek(0);
      }
      showOpeningFrame = false;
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
      const promptHtml = renderPromptExcerptsHtml(ev.input.prompts);
      const summaryHtml = !promptHtml && ev.input.summary ? `<p style="margin:0 0 8px;">${esc(ev.input.summary)}</p>` : "";
      const fieldsHtml = ev.input.fields ?
        `<dl class="detail-kv">${Object.entries(ev.input.fields)
            .map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(JSON.stringify(v))}</dd>`)
            .join("")}</dl>` :
        "";
      blocks.push(`
        <div class="detail-block">
          <h3>Input ${ev.input.to ? `→ ${esc(ev.input.to)}` : ""}</h3>
          ${summaryHtml}
          ${promptHtml}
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
            <h3>Action Matrix (${ev.output.rows.length} × ${ev.output.rows[0]?.length || 0})</h3>
            <pre class="code-block">${esc(preview)}</pre>
          </div>
        `);
      }
    }

    if (ev.source) {
      const sourceRows = [
        ev.source.log_path ? ["Log Path", ev.source.log_path] : null,
        ev.source.evidence_dir ? ["Evidence Dir", ev.source.evidence_dir] : null,
        ev.source.run_dir && ev.source.run_dir !== ev.source.evidence_dir ? ["Run Dir", ev.source.run_dir] : null,
      ].filter(Boolean);
      if (sourceRows.length) {
        blocks.push(`
          <div class="detail-block">
            <h3>Source Log</h3>
            <dl class="detail-kv">
              ${sourceRows.map(([k, v]) => `<dt>${esc(k)}</dt><dd class="detail-path">${esc(v)}</dd>`).join("")}
            </dl>
          </div>
        `);
      }
    }

    $("detail-body").innerHTML = blocks.join("");
    $("detail-body").append(live.details(ev));
  }

  function openDetail() {
    if (!currentRun) return;
    renderDetailDrawer(cursor);
    $("detail-dialog").showModal();
  }

  /* ---------------- Camera Mode ---------------- */
  function setCamMode(mode, hasFrames = !!(currentRun && frameFor(currentRun, currentRun.events[cursor]?.sequence))) {
    camMode = mode;

    $("stage-empty").hidden = hasFrames;
    $("btn-expand").disabled = !hasFrames;
    $("stage-single").hidden = !hasFrames || mode !== "head";
    $("stage-triple").hidden = !hasFrames || mode !== "triple";
    document.querySelectorAll("[data-cam-mode]").forEach((b) => {
      b.disabled = !hasFrames;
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

  $("traj-list").addEventListener("error", (e) => {
    if (e.target?.tagName === "IMG") e.target.hidden = true;
  }, true);

  $("traj-list").addEventListener("click", (e) => {
    const card = e.target.closest("[data-run-id]");
    if (!card) return;
    const target = runs.find((r) => r.id === card.dataset.runId);
    if (target && target.id !== selectedId) {
      if (live) live.select(target);
      else selectRun(target);
    }
  });

  document.querySelector(".cam-mode-switch").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-cam-mode]");
    if (btn) setCamMode(btn.dataset.camMode);
  });

  function jumpToRole(role) {
    stopPlay();
    const nextIndex = currentRun.events.findIndex((event, index) => index > cursor && event.role === role);
    const firstIndex = currentRun.events.findIndex(event => event.role === role);
    const target = nextIndex !== -1 ? nextIndex : firstIndex;
    if (target !== -1) {
      seek(target);
    }
  }

  $("phase-bar").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-phase]");
    if (!btn || btn.disabled || !currentRun) return;
    jumpToRole(btn.dataset.phase);
  });

  $("fw-nodes").addEventListener("click", (e) => {
    const node = e.target.closest("[data-role]");
    if (!node || !currentRun) return;
    if (node.classList.contains("disabled")) return;
    jumpToRole(node.dataset.role);
  });

  $("btn-play").addEventListener("click", togglePlay);
  $("btn-prev").addEventListener("click", () => {
    stopPlay();
    if (cursor > 0) {
      seek(cursor - 1);
    }
  });
  $("btn-next").addEventListener("click", () => {
    stopPlay();
    stepNext();
  });

  $("scrubber").addEventListener("input", (e) => {
    stopPlay();
    seek(Number(e.target.value) || 0);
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
    seek(Number(li.dataset.evIdx));
  });

  $("btn-open-detail").addEventListener("click", openDetail);
  $("detail-prev").addEventListener("click", () => {
    if (cursor > 0) {
      stopPlay();
      seek(cursor - 1);
    }
  });
  $("detail-next").addEventListener("click", () => {
    if (currentRun && cursor < currentRun.events.length - 1) {
      stopPlay();
      seek(cursor + 1);
    }
  });

  // Lightbox for images
  function openImageModal(src, title) {
    $("lightbox-img").src = src;
    $("image-dialog-title").textContent = title;
    $("image-dialog").showModal();
  }

  function expandHeadCamera() {
    openImageModal($("stage-main-img").src, `${currentRun._shortName} · Head · Step ${pad3(frameFor(currentRun, currentRun.events[cursor].sequence)?.step ?? currentRun.events[cursor].step)}`);
  }

  $("stage-single").addEventListener("click", expandHeadCamera);
  $("btn-expand").addEventListener("click", expandHeadCamera);

  $("stage-triple").addEventListener("click", (e) => {
    const tile = e.target.closest(".cam-tile");
    if (!tile) return;
    const img = tile.querySelector("img");
    const cap = tile.querySelector("figcaption")?.textContent || "Camera";
    openImageModal(img.src, `${currentRun._shortName} · ${cap} · Step ${pad3(frameFor(currentRun, currentRun.events[cursor].sequence)?.step ?? currentRun.events[cursor].step)}`);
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
        seek(cursor - 1);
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

  function showMessage(text) {
    $("record-message").textContent = text;
    $("record-message").hidden = !text;
  }

  const shell = document.querySelector(".shell");
  shell.classList.add("waiting");
  document.querySelector(".status-right").textContent = "RoboUse-RSI Trajectory Replay";
  document.querySelector(".status-sync").textContent = "Reading local records";
  $("stage-empty").textContent = "No camera frame recorded by this event.";
  showMessage("Reading experiment directory…");
  import("./live.js").then(({
    connectViewer
  }) => {
    live = connectViewer({
      list(choices) {
        runs = choices;
        populateFacetSelects();
        renderTrajList();
      },
      message: showMessage,
      wait(choice) {
        stopPlay();
        currentRun = null;
        $("event-timeline").replaceChildren();
        $("detail-body").replaceChildren();
        selectedId = choice?.id;
        shell.classList.add("waiting");
        $("status-traj").textContent = choice?._shortName || "Experiment directory";
        $("crumb-env").textContent = choice?.benchmark || "—";
        $("crumb-method").textContent = choice?.method || "—";
        $("crumb-title").textContent = choice?._shortName || "Waiting for trajectory";
        if ($("detail-dialog").open) $("detail-dialog").close();
        renderTrajList();
        showMessage(choice ? "Loading episode records…" : "No experiments recorded.");
      },
      display(run) {
        shell.classList.remove("waiting");
        prepare(run);
        selectRun(run, true);
      }
    });
  }).catch(err => showMessage("Could not load experiment viewer: " + err.message));
})();
