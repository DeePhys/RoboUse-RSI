(() => {
  const tabs = [...document.querySelectorAll('[data-benchmark]')];
  const panel = document.querySelector('#benchmark-panel');
  const titleEl = document.querySelector('#benchmark-name');
  const filtersEl = document.querySelector('#benchmark-subsets');
  const scaleEl = document.querySelector('#benchmark-scale');
  const updatedEl = document.querySelector('#benchmark-updated');
  const headEl = document.querySelector('#benchmark-thead');
  const bodyEl = document.querySelector('#benchmark-results');
  const captionEl = document.querySelector('#benchmark-caption');
  const noteEl = document.querySelector('#benchmark-note');
  const tasksBox = document.querySelector('#benchmark-tasks-box');
  const tasksSummary = document.querySelector('#benchmark-tasks-summary');
  const tasksTable = document.querySelector('#benchmark-tasks-table');

  if (!tabs.length || !panel || !bodyEl) return;

  let selected = tabs[0].dataset.benchmark;
  const filterState = new Map();
  let catalog = null;
  let failed = false;
  let sortKey = 'successRate';
  let descending = true;

  function fmtPct(sr) {
    if (sr == null) return null;
    return `${(sr * 100).toFixed(1)}%`;
  }

  function pctNum(sr) {
    if (sr == null) return 0;
    return Math.max(0, Math.min(100, Number((sr * 100).toFixed(1))));
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }

  function filterApplies(filter, values) {
    if (!filter.when) return true;
    return Object.entries(filter.when).every(([k, v]) => values[k] === v);
  }

  function activeFiltersFor(benchmark, values) {
    return (benchmark.filters || []).filter(f => filterApplies(f, values));
  }

  function getActiveFilters(benchmark) {
    let state = filterState.get(benchmark.id);
    if (!state) {
      state = {
        ...(benchmark.defaultFilters || {})
      };
      for (const f of benchmark.filters || []) {
        if (!state[f.id] && f.options?.length) state[f.id] = f.options[0].id;
      }
      filterState.set(benchmark.id, state);
    }
    return state;
  }

  function getSliceKey(benchmark, values) {
    return activeFiltersFor(benchmark, values).map(f => values[f.id]).join('|');
  }

  function benchmarkHasData(benchmark) {
    return Object.values(benchmark.slices || {}).some(s => (s.results || []).length > 0);
  }

  function optionHasData(benchmark, values, filterId, optionId) {
    const candidate = {
      ...values,
      [filterId]: optionId
    };
    const slices = benchmark.slices || {};
    const active = activeFiltersFor(benchmark, candidate);
    const exactKey = active.map(f => candidate[f.id]).join('|');
    if ((slices[exactKey]?.results || []).length > 0) return true;

    // Also allow selecting a top-level filter (e.g. subset) if ANY downstream variant under it has data
    const filterIdx = active.findIndex(f => f.id === filterId);
    if (filterIdx === -1) return false;
    for (const [k, s] of Object.entries(slices)) {
      if (!(s.results || []).length) continue;
      const parts = k.split('|');
      if (parts[filterIdx] === optionId) {
        let prefixMatches = true;
        for (let i = 0; i < filterIdx; i++) {
          if (parts[i] !== candidate[active[i].id]) {
            prefixMatches = false;
            break;
          }
        }
        if (prefixMatches) return true;
      }
    }
    return false;
  }

  function getDefaultSlice(benchmark) {
    const defaults = {
      ...(benchmark.defaultFilters || {})
    };
    for (const f of benchmark.filters || []) {
      if (!defaults[f.id] && f.options?.length) defaults[f.id] = f.options[0].id;
    }
    const key = getSliceKey(benchmark, defaults);
    return benchmark.slices?.[key] || {
      results: [],
      tasks: []
    };
  }

  function getSelectionMeta(benchmark, values) {
    const labels = [];
    let taskCount = null;
    for (const f of activeFiltersFor(benchmark, values)) {
      const opt = (f.options || []).find(o => o.id === values[f.id]) || f.options?.[0];
      if (!opt) continue;
      labels.push(opt.label);
      if (opt.tasks != null) taskCount = opt.tasks;
    }
    const scale = taskCount != null && benchmark.runsPerTask ?
      `${taskCount} Tasks · ${benchmark.runsPerTask} Runs/Task` :
      '';
    return {
      labels,
      taskCount,
      scale
    };
  }

  function updateTabAvailability() {
    if (!catalog) return;
    const byId = new Map(catalog.benchmarks.map(b => [b.id, b]));
    const anyBenchHasData = catalog.benchmarks.some(benchmarkHasData);

    for (const tab of tabs) {
      const id = tab.dataset.benchmark;
      const hasData = id === 'overview' ?
        anyBenchHasData :
        Boolean(byId.get(id) && benchmarkHasData(byId.get(id)));
      tab.disabled = !hasData;
      tab.setAttribute('aria-disabled', String(!hasData));
      if (!hasData) {
        tab.title = 'Coming Soon';
      } else {
        tab.removeAttribute('title');
      }
    }

    const currentTab = tabs.find(t => t.dataset.benchmark === selected);
    if (!currentTab || currentTab.disabled) {
      const firstEnabled = tabs.find(t => !t.disabled);
      if (firstEnabled) selected = firstEnabled.dataset.benchmark;
    }
  }

  function renderHeader(columns) {
    const tr = document.createElement('tr');
    for (const col of columns) {
      const th = document.createElement('th');
      th.scope = 'col';
      if (col.className) th.className = col.className;
      if (col.sortKey && !col.disabled) {
        const isCurrent = sortKey === col.sortKey;
        th.setAttribute('aria-sort', isCurrent ? (descending ? 'descending' : 'ascending') : 'none');
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.dataset.sort = col.sortKey;
        const labelHtml = col.subLabel ?
          `<span class="th-stack"><span>${col.label}</span><small>${col.subLabel}</small></span>` :
          col.label;
        btn.innerHTML = `${labelHtml}<span class="sort-arrow" aria-hidden="true">${isCurrent ? (descending ? '↓' : '↑') : '↕'}</span>`;
        btn.addEventListener('click', () => {
          descending = sortKey === col.sortKey ? !descending : true;
          sortKey = col.sortKey;
          render();
        });
        th.append(btn);
      } else if (col.subLabel) {
        th.innerHTML = `<span class="th-stack is-muted"><span>${col.label}</span><small>${col.subLabel}</small></span>`;
      } else {
        th.textContent = col.label;
      }
      tr.append(th);
    }
    headEl.replaceChildren(tr);
  }

  function makeRankBadge(rank) {
    if (rank == null) return el('span', 'rank-badge is-empty', '—');
    const cls = rank === 1 ? 'rank-badge is-gold' :
      rank === 2 ? 'rank-badge is-silver' :
      rank === 3 ? 'rank-badge is-bronze' :
      'rank-badge';
    return el('span', cls, String(rank));
  }

  function makeMethodCell(method, isPending = false) {
    const th = document.createElement('th');
    th.scope = 'row';
    th.className = 'col-method';
    if (isPending) {
      th.append(el('span', 'method-pending', method.name));
      return th;
    }
    const link = document.createElement('a');
    link.href = method.url;
    link.target = '_blank';
    link.rel = 'noopener';
    link.textContent = method.name;
    th.append(link);
    return th;
  }

  function makeSrCell(sr) {
    const td = document.createElement('td');
    td.className = 'col-sr';
    if (sr == null) {
      td.setAttribute('aria-label', 'Not reported');
      td.append(el('span', 'cell-empty', '—'));
      return td;
    }
    const pct = pctNum(sr);
    td.style.setProperty('--pct', String(pct));
    td.dataset.reported = 'true';
    const wrap = el('div', 'sr-meter');
    const val = el('span', 'sr-value', fmtPct(sr));
    const track = el('span', 'sr-track');
    track.setAttribute('aria-hidden', 'true');
    const fill = el('span', 'sr-fill');
    fill.style.width = `${pct}%`;
    track.append(fill);
    wrap.append(val, track);
    td.append(wrap);
    return td;
  }

  function renderFilterControls(benchmark, values) {
    if (!filtersEl) return;
    const filters = activeFiltersFor(benchmark, values);
    if (!filters.length) {
      filtersEl.hidden = true;
      filtersEl.replaceChildren();
      return;
    }
    filtersEl.hidden = false;
    const rows = filters.map(f => {
      const picker = el('div', 'subset-picker');
      const label = el('span', 'subset-label', f.label);
      const group = el('div', 'subset-options');
      group.setAttribute('role', 'group');
      group.setAttribute('aria-label', `${benchmark.name} ${f.label}`);

      const orderedOptions = [...(f.options || [])].sort((a, b) => {
        const aEnabled = values[f.id] === a.id || optionHasData(benchmark, values, f.id, a.id);
        const bEnabled = values[f.id] === b.id || optionHasData(benchmark, values, f.id, b.id);
        return Number(bEnabled) - Number(aEnabled);
      });

      for (const opt of orderedOptions) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'subset-btn';
        btn.textContent = opt.label;
        const isSelected = values[f.id] === opt.id;
        const enabled = isSelected || optionHasData(benchmark, values, f.id, opt.id);
        btn.setAttribute('aria-pressed', String(isSelected));
        btn.disabled = !enabled;
        if (!enabled) {
          btn.setAttribute('aria-disabled', 'true');
          btn.title = 'Coming Soon';
        } else {
          btn.addEventListener('click', () => {
            if (values[f.id] === opt.id) return;
            values[f.id] = opt.id;
            sortKey = 'successRate';
            descending = true;
            render();
          });
        }
        group.append(btn);
      }
      picker.append(label, group);
      return picker;
    });
    filtersEl.replaceChildren(...rows);
  }

  function renderSingleBenchmark(benchmark) {
    const values = getActiveFilters(benchmark);
    const key = getSliceKey(benchmark, values);
    const slice = benchmark.slices?.[key] || {
      results: [],
      tasks: []
    };
    const meta = getSelectionMeta(benchmark, values);
    const results = new Map((slice.results || []).map(r => [r.methodId, r]));

    titleEl.textContent = benchmark.name;
    renderFilterControls(benchmark, values);
    if (scaleEl) {
      scaleEl.textContent = meta.scale;
      scaleEl.hidden = !meta.scale;
    }
    captionEl.textContent = `${benchmark.name} (${meta.labels.join(' · ')}) method success rates.`;

    if (sortKey !== 'successRate') {
      sortKey = 'successRate';
      descending = true;
    }

    renderHeader([{
      label: '#',
      className: 'col-rank'
    }, {
      label: 'Method',
      className: 'col-method'
    }, {
      label: 'Task Avg. SR',
      sortKey: 'successRate',
      className: 'col-sr'
    }, ]);

    const rankedIds = [...(slice.results || [])]
      .sort((a, b) => (b.successRate ?? -1) - (a.successRate ?? -1))
      .map(r => r.methodId);
    const rankMap = new Map(rankedIds.map((id, i) => [id, i + 1]));

    const sortedMethods = [...catalog.methods].sort((a, b) => {
      const va = results.get(a.id)?.successRate;
      const vb = results.get(b.id)?.successRate;
      if (va == null && vb == null) return 0;
      if (va == null) return 1;
      if (vb == null) return -1;
      return descending ? vb - va : va - vb;
    });

    bodyEl.replaceChildren(...sortedMethods.map(method => {
      const r = results.get(method.id);
      const rank = rankMap.get(method.id) ?? null;
      const tr = document.createElement('tr');
      if (!r) tr.className = 'is-pending';
      else if (rank === 1) tr.className = 'is-top is-rank-1';
      else if (rank && rank <= 3) tr.className = `is-top is-rank-${rank}`;
      if (r) tr.style.setProperty('--pct', String(pctNum(r.successRate)));

      const rankTd = el('td', 'col-rank');
      rankTd.append(makeRankBadge(rank));
      tr.append(rankTd, makeMethodCell(method, !r), makeSrCell(r?.successRate ?? null));
      return tr;
    }));

    const labelStr = meta.labels.join(' · ');
    noteEl.textContent = slice.note ||
      `${benchmark.name} ${labelStr} evaluation is queued under the unified RoboUse-RSI protocol.`;
    renderTaskBreakdown(slice);
  }

  function renderTaskBreakdown(slice) {
    if (!tasksBox || !tasksTable || !tasksSummary) return;
    if (!slice.tasks || !slice.tasks.length) {
      tasksBox.hidden = true;
      return;
    }
    tasksBox.hidden = false;
    const activeMethods = catalog.methods.filter(m =>
      (slice.results || []).some(r => r.methodId === m.id)
    ).sort((a, b) => {
      const ra = slice.results.find(r => r.methodId === a.id)?.successRate ?? -1;
      const rb = slice.results.find(r => r.methodId === b.id)?.successRate ?? -1;
      return rb - ra;
    });

    tasksSummary.textContent = `Per-Task Breakdown (${slice.tasks.length} Tasks)`;

    const thead = document.createElement('thead');
    const hrow = document.createElement('tr');
    hrow.append(el('th', 'task-col-name', 'Task'));
    for (const m of activeMethods) {
      hrow.append(el('th', 'task-col-val', m.name));
    }
    thead.append(hrow);

    const tbody = document.createElement('tbody');
    for (const task of slice.tasks) {
      const tr = document.createElement('tr');
      const th = document.createElement('th');
      th.scope = 'row';
      th.className = 'task-col-name';
      th.innerHTML = `<span class="task-id">${task.id}</span><span>${task.name}</span>`;
      tr.append(th);

      let bestSr = -1;
      for (const m of activeMethods) {
        const sr = task.values[m.id];
        if (typeof sr === 'number' && sr > bestSr) bestSr = sr;
      }

      for (const m of activeMethods) {
        const td = document.createElement('td');
        td.className = 'task-col-val';
        const sr = task.values[m.id];
        if (typeof sr !== 'number') {
          td.append(el('span', 'cell-empty', '—'));
        } else {
          const pct = pctNum(sr);
          td.style.setProperty('--pct', String(pct));
          td.dataset.reported = 'true';
          if (bestSr > 0 && sr === bestSr) td.classList.add('is-best');
          td.innerHTML = `<strong>${Math.round(sr * 100)}%</strong>`;
        }
        tr.append(td);
      }
      tbody.append(tr);
    }

    tasksTable.replaceChildren(thead, tbody);
  }

  function renderOverview() {
    titleEl.textContent = 'All Benchmarks';
    if (filtersEl) {
      filtersEl.hidden = true;
      filtersEl.replaceChildren();
    }
    if (scaleEl) {
      scaleEl.textContent = 'Default Evaluation Subsets';
      scaleEl.hidden = false;
    }
    captionEl.textContent = 'Cross-benchmark task-averaged success rates across all five RoboUse-RSI benchmarks.';

    const activeBenchIds = catalog.benchmarks.filter(benchmarkHasData).map(b => b.id);
    if (!activeBenchIds.includes(sortKey)) {
      sortKey = activeBenchIds[0] || 'robodojo';
      descending = true;
    }

    renderHeader([{
        label: 'Method',
        className: 'col-method'
      },
      ...catalog.benchmarks.map(b => ({
        label: b.name,
        subLabel: b.overviewSubLabel || null,
        sortKey: b.id,
        disabled: !benchmarkHasData(b),
        className: 'col-sr col-bench',
      })),
    ]);

    const benchMaps = new Map(
      catalog.benchmarks.map(b => {
        const defSlice = getDefaultSlice(b);
        return [b.id, new Map((defSlice.results || []).map(r => [r.methodId, r]))];
      })
    );

    const sortedMethods = [...catalog.methods].sort((a, b) => {
      const map = benchMaps.get(sortKey);
      const va = map?.get(a.id)?.successRate;
      const vb = map?.get(b.id)?.successRate;
      if (va == null && vb == null) {
        const aAny = catalog.benchmarks.some(bm => benchMaps.get(bm.id)?.has(a.id));
        const bAny = catalog.benchmarks.some(bm => benchMaps.get(bm.id)?.has(b.id));
        return Number(bAny) - Number(aAny);
      }
      if (va == null) return 1;
      if (vb == null) return -1;
      return descending ? vb - va : va - vb;
    });

    bodyEl.replaceChildren(...sortedMethods.map(method => {
      const tr = document.createElement('tr');
      let anyReported = false;
      const cells = [];
      for (const b of catalog.benchmarks) {
        const r = benchMaps.get(b.id)?.get(method.id);
        if (r) anyReported = true;
        const td = makeSrCell(r?.successRate ?? null);
        td.classList.add('col-bench');
        cells.push(td);
      }
      tr.append(makeMethodCell(method, !anyReported), ...cells);
      if (!anyReported) tr.className = 'is-pending';
      return tr;
    }));

    noteEl.textContent = 'Task-averaged success rates (%) on each benchmark\'s default subset. Select an active benchmark tab above to inspect per-task breakdowns.';
    if (tasksBox) tasksBox.hidden = true;
  }

  function render() {
    if (catalog) updateTabAvailability();

    const selectedTab = tabs.find(tab => tab.dataset.benchmark === selected && !tab.disabled) ||
      tabs.find(tab => !tab.disabled) ||
      tabs[0];
    selected = selectedTab.dataset.benchmark;
    panel.setAttribute('aria-labelledby', selectedTab.id);
    panel.dataset.view = selected === 'overview' ? 'overview' : 'single';

    for (const tab of tabs) {
      const active = tab === selectedTab;
      tab.setAttribute('aria-selected', String(active));
      tab.tabIndex = active && !tab.disabled ? 0 : -1;
    }

    if (failed) {
      titleEl.textContent = selectedTab.textContent;
      if (scaleEl) scaleEl.textContent = 'Results unavailable';
      return;
    }
    if (!catalog) return;

    if (updatedEl && catalog.updatedAt) {
      updatedEl.textContent = `Updated ${catalog.updatedAt}`;
    }

    if (selected === 'overview') {
      renderOverview();
    } else {
      const benchmark = catalog.benchmarks.find(b => b.id === selected);
      if (benchmark) renderSingleBenchmark(benchmark);
    }
  }

  function choose(tab, focus = false) {
    if (tab.disabled) return;
    const next = tab.dataset.benchmark;
    if (next !== selected) {
      selected = next;
      sortKey = next === 'overview' ? 'robodojo' : 'successRate';
      descending = true;
    }
    render();
    if (focus) tab.focus();
  }

  tabs.forEach(tab => {
    tab.addEventListener('click', () => choose(tab));
    tab.addEventListener('keydown', event => {
      const enabled = tabs.filter(t => !t.disabled);
      const pos = enabled.indexOf(tab);
      if (pos === -1) return;
      let nextTab;
      if (event.key === 'ArrowRight') nextTab = enabled[(pos + 1) % enabled.length];
      if (event.key === 'ArrowLeft') nextTab = enabled[(pos - 1 + enabled.length) % enabled.length];
      if (event.key === 'Home') nextTab = enabled[0];
      if (event.key === 'End') nextTab = enabled[enabled.length - 1];
      if (!nextTab) return;
      event.preventDefault();
      choose(nextTab, true);
    });
  });

  fetch(new URL('./benchmark-results.json?v=8', document.baseURI))
    .then(response => {
      if (!response.ok) throw new Error('Results unavailable');
      return response.json();
    })
    .then(data => {
      if (!data || !Array.isArray(data.methods) || !Array.isArray(data.benchmarks)) {
        throw new Error('Invalid benchmark catalog');
      }
      catalog = data;
      render();
    })
    .catch(() => {
      failed = true;
      render();
    });
})();
