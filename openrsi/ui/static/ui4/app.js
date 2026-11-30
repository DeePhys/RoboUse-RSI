'use strict';

// This page reuses the original LLM and Policy controllers unchanged. Functional
// roles are a separate read-only projection, not five extra agents or a pipeline.
(() => {
  const byId = id => document.getElementById(id);
  const definitions = [
    ['orchestration', 'Orchestration', 'Agents, workflows & coordination', [
      ['agents_workflows', 'Agents & workflows'],
      ['plans_recovery', 'Plans & recovery'],
      ['supervision_handoff', 'Supervision & handoff'],
      ['explore_freeze_test', 'Explore · freeze · test'],
    ]],
    ['context', 'Context', 'Information available to the model', [
      ['history_demonstrations', 'History & demonstrations'],
      ['selection_retrieval', 'Selection & retrieval'],
      ['input_assembly', 'Model input assembly'],
      ['knowledge_versions', 'Knowledge & versions'],
    ]],
    ['execution', 'Execution', 'From decisions to robot actions', [
      ['action_chunks_policies', 'Action chunks & policies'],
      ['persistent_python', 'Persistent Python'],
      ['skills_tools', 'Skills & tool dispatch'],
      ['budgets_receipts', 'Budgets & receipts'],
    ]],
    ['evaluation', 'Evaluation', 'Checks, evidence & measured outcomes', [
      ['detection_verification', 'Detection & verification'],
      ['diagnosis_evidence', 'Diagnosis & evidence'],
      ['task_cost_metrics', 'Task & cost metrics'],
      ['experiment_comparisons', 'Experiment comparisons'],
    ]],
    ['learning', 'Learning', 'Reusable knowledge from experience', [
      ['experience_distillation', 'Experience distillation'],
      ['skill_lesson_drafts', 'Skill / lesson drafts'],
      ['revision_validation', 'Revision & validation'],
      ['reusable_plans', 'Reusable plans'],
    ]],
  ];
  const ui = {
    context: '',
    data: null,
    error: '',
    request: null,
    lastFetch: 0,
    selected: null,
    signature: '',
    loading: false,
    wasMore: false,
    generation: 0,
    streams: {},
    streamKey: '',
    detailSignature: '',
  };
  const statusNames = {
    enabled: 'Enabled',
    disabled: 'Not enabled',
    unknown: 'Not recorded'
  };
  const make = (tag, className = '', text) => {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
  };
  const array = value => Array.isArray(value) ? value : [];
  const normalizeState = value => ['enabled', 'disabled'].includes(value) ? value : 'unknown';
  const currentContext = () => typeof state !== 'undefined' && state.key ? `${state.key}\u0000${state.episode}\u0000${state.generation}` : '';

  function roles() {
    return definitions.map(([id, label, summary, features]) => {
      const saved = array(ui.data?.roles).find(role => role.id === id);
      return {
        ...saved,
        id,
        label,
        summary: saved?.summary || summary,
        state: normalizeState(saved?.state) === 'unknown' && array(ui.streams[id]).length ? 'enabled' : normalizeState(saved?.state),
        implementations: array(saved?.implementations),
        sources: array(saved?.sources),
        features: features.map(([key, name]) => {
          const feature = array(saved?.features).find(item => item.id === key);
          return {
            ...feature,
            id: key,
            label: name,
            state: normalizeState(feature?.state),
            evidence: array(feature?.evidence),
            sources: array(feature?.sources)
          };
        }),
      };
    });
  }

  function card(role) {
    const section = make('section', `function-card function-stream ${role.state}`);
    section.dataset.role = role.id;
    section.setAttribute('aria-label', `${role.label} · ${statusNames[role.state]}`);
    const header = make('div', 'function-card-heading');
    const heading = make('button', 'function-open');
    heading.type = 'button';
    heading.dataset.role = role.id;
    heading.setAttribute('aria-label', `Inspect ${role.label} configuration · ${statusNames[role.state]}`);
    heading.title = 'Inspect module configuration';
    heading.append(make('span', 'function-card-title', role.label), make('span', `function-state ${role.state}`, statusNames[role.state]));
    heading.addEventListener('click', () => openRole(role.id));
    header.append(heading);
    header.append(make('p', 'function-stream-subtitle', definitions.find(item => item[0] === role.id)[2]));
    const count = make('span', 'function-stream-count', '0');
    count.id = `${role.id}-stream-count`;
    header.append(count);
    section.append(header);
    const body = make('div', 'role-events');
    body.id = `${role.id}-stream-events`;
    body.setAttribute('aria-label', `${role.label} interactions`);
    body.addEventListener('wheel', event => {
      if (event.deltaY < 0) byId('follow').checked = false;
    }, {
      passive: true
    });
    section.append(body);
    return section;
  }

  function preview(value) {
    if (value === undefined) return 'Not recorded';
    if (value === null) return 'Empty result (null)';
    if (typeof value !== 'object') return String(value).replace(/\s+/g, ' ').slice(0, 180);
    if (value.artifact_ref) return `Recorded ${value.encoding || 'data'} attachment · Open to inspect`;
    for (const key of ['text', 'reason', 'instruction', 'prompt', 'stdout', 'code']) {
      if (typeof value[key] === 'string' && value[key]) return preview(value[key]);
    }
    if (Array.isArray(value)) return value.length ? `${value.length} items · ${preview(value[0])}` : 'Empty list';
    const fields = Object.entries(value).slice(0, 5).map(([key, item]) => {
      const label = key.replace(/_/g, ' ');
      return `${label}: ${typeof item === 'object' && item !== null ? Array.isArray(item) ? `${item.length} items` : 'recorded data' : String(item)}`;
    });
    return (fields.join(' · ') || 'Empty object').slice(0, 180);
  }

  function streamMatches(row) {
    if (state.role && row.event?.role !== state.role) return false;
    if (!state.search) return true;
    return JSON.stringify([row.title, row.input, row.output, row.error, row.event]).toLowerCase().includes(state.search.toLowerCase());
  }

  function drawStreams() {
    for (const role of roles()) {
      const body = byId(`${role.id}-stream-events`);
      if (!body) continue;
      const all = array(ui.streams[role.id]);
      const rows = all.filter(streamMatches);
      const signature = JSON.stringify([role.state, ui.loading, ui.context, state.search, state.role, rows.map(row => [row.id, row.status, row.sequence, row.duration_ms])]);
      if (body.dataset.signature === signature) continue;
      body.dataset.signature = signature;
      const scroll = body.scrollTop;
      const focused = body.contains(document.activeElement) ? document.activeElement.dataset.callId : null;
      body.replaceChildren();
      byId(`${role.id}-stream-count`).textContent = `${rows.length}${rows.length !== all.length ? ` / ${all.length}` : ''}`;
      byId(`${role.id}-stream-count`).title = 'Interactions in the loaded history window';
      if (!rows.length) {
        const empty = make('div', 'role-stream-empty');
        const inactive = role.state !== 'enabled';
        const title = state.search || state.role ? 'No matching interactions' : role.state === 'disabled' ? 'Module not enabled' : role.state === 'unknown' ? 'Module not recorded' : 'No interactions recorded';
        const note = state.search || state.role ? 'Adjust the activity filters to inspect recorded calls.' : inactive ? role.state === 'disabled' ? 'This method does not enable this module in the saved configuration.' : 'The saved run does not establish whether this module is used.' : 'Input and output appear here when this module records a call.';
        empty.append(make('span', 'role-empty-symbol', inactive ? '—' : '⇄'), make('strong', '', title), make('p', '', note));
        body.append(empty);
      }
      for (const row of rows) {
        const button = make('button', 'role-call');
        button.type = 'button';
        button.dataset.callId = row.id;
        const top = make('div', 'role-call-top');
        top.append(make('time', 'role-call-time', time(row.timestamp)), make('span', 'role-call-title', row.title), make('span', `role-call-state${row.status === 'Failed' ? ' failed' : ''}`, row.status));
        const io = make('div', 'role-call-io');
        for (const [label, value] of [
            ['Input', preview(row.input)],
            ['Output', row.output === undefined && row.status === 'Running' ? 'Awaiting response…' : preview(row.output)]
          ]) {
          const line = make('div', 'role-io-row');
          line.append(make('span', 'role-io-label', label), make('span', 'role-io-preview', value));
          io.append(line);
        }
        if (row.error !== undefined && row.error !== null) {
          const error = make('div', 'role-io-row role-io-error');
          error.append(make('span', 'role-io-label', 'Error'), make('span', 'role-io-preview', preview(row.error)));
          io.append(error);
        }
        const meta = [row.sourceLabel, typeof row.duration_ms === 'number' ? `${(row.duration_ms / 1000).toFixed(2)}s` : ''].filter(Boolean).join(' · ');
        button.append(top, io, make('small', 'role-call-source', meta));
        button.title = `Inspect ${role.label} input and output`;
        button.addEventListener('click', () => openCall(role.id, row.id));
        body.append(button);
      }
      body.scrollTop = byId('follow').checked ? body.scrollHeight : scroll;
      if (focused)[...body.querySelectorAll('.role-call')].find(button => button.dataset.callId === focused)?.focus({
        preventScroll: true
      });
    }
  }

  function updateStreams() {
    if (!ui.context) return;
    const key = JSON.stringify([ui.context, state.cursor, llmState.cursor, state.search, state.role]);
    if (key === ui.streamKey) return;
    ui.streamKey = key;
    ui.streams = RoboUseRoleStreams.projectRoleCalls({
      events: state.events,
      dialogues: llmState.items,
      runKey: state.key
    });
    for (const row of Object.values(ui.streams).flat()) {
      const role = row.event?.role;
      if (role && ![...byId('role').options].some(option => option.value === role)) byId('role').add(new Option(roleNames[role] || role, role));
    }
    render();
    drawStreams();
    if (byId('function-dialog').open && ui.selected?.callId) renderDetail();
  }

  function render() {
    const signature = JSON.stringify([ui.context, ui.loading, ui.data, ui.error, roles().map(role => [role.id, role.state])]);
    if (signature !== ui.signature) {
      ui.signature = signature;
      const active = document.activeElement;
      const scrolls = new Map([...byId('functional-roles').querySelectorAll('.role-events')].map(body => [body.id, body.scrollTop]));
      const focus = byId('functional-roles').contains(active) ? {
        role: active.closest('[data-role]')?.dataset.role,
        callId: active.dataset.callId
      } : null;
      byId('functional-roles').replaceChildren(...roles().map(card));
      drawStreams();
      if (!byId('follow').checked)
        for (const [id, scroll] of scrolls) byId(id).scrollTop = scroll;
      if (focus) {
        const target = focus.callId ? [...byId('functional-roles').querySelectorAll('.role-call')].find(button => button.dataset.callId === focus.callId) : byId('functional-roles').querySelector(`button[data-role="${focus.role}"]`);
        target?.focus({
          preventScroll: true
        });
      }
      const selectedRun = typeof state !== 'undefined' ? state.runs.find(run => run.key === state.key) : null;
      const method = ui.data?.method?.label || selectedRun?.manifest?.experiment?.method || '';
      byId('method-badge').textContent = method;
      byId('method-badge').hidden = !method;
      byId('functional-note').textContent = ui.error ? 'Functional metadata unavailable. Model and policy records remain available.' :
        !ui.context ? 'Select an experiment to inspect module input and output.' :
        ui.loading && !ui.data ? 'Reading this experiment’s functional configuration…' :
        'Recorded module calls · Select an interaction to inspect input and output';
      if (byId('functional-status')) {
        byId('functional-status').hidden = true;
        byId('functional-status').textContent = ui.error ? 'Read error' : ui.loading ? 'Reading…' : ui.data?.source?.label || 'Awaiting configuration';
        byId('functional-status').title = ui.error || ui.data?.source?.label || '';
      }
      if (byId('functional-refresh')) byId('functional-refresh').disabled = !ui.context || ui.loading;
      if (typeof sizeActivity === 'function') requestAnimationFrame(sizeActivity);
      if (byId('function-dialog').open) renderDetail();
    }
  }

  async function refresh(force = false) {
    const context = currentContext();
    if (!context || ui.request?.context === context) return;
    if (!force && Date.now() - ui.lastFetch < 10000) return;
    const request = {
      context,
      generation: ui.generation,
      run: state.key,
      episode: state.episode
    };
    ui.request = request;
    ui.loading = true;
    ui.lastFetch = Date.now();
    render();
    try {
      const params = new URLSearchParams({
        run: request.run
      });
      if (request.episode) params.set('episode', request.episode);
      const response = await fetch('/api/capabilities?' + params, {
        signal: AbortSignal.timeout(15000)
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
      if (context !== currentContext() || request.generation !== ui.generation) return;
      ui.data = data;
      ui.error = '';
    } catch (error) {
      if (context !== currentContext() || request.generation !== ui.generation) return;
      ui.error = error.message;
      // Do not retain capabilities from another run, or invent disabled roles.
    } finally {
      if (ui.request === request) ui.request = null;
      if (context === currentContext() && request.generation === ui.generation) {
        ui.loading = false;
        render();
      }
    }
  }

  function findEvidence(reference) {
    const same = row => row.episode_id === reference.episode_id && row.event_id === reference.event_id;
    for (const row of llmState.items) {
      if (same(row) || array(row.interaction?.sources).some(same)) return {
        row,
        model: true
      };
    }
    for (const category of Object.keys(state.events)) {
      for (const row of state.events[category]) {
        if (same(row) || array(row.policyCall?.sources).some(same)) return {
          row,
          model: false
        };
      }
    }
    return null;
  }

  function section(title) {
    const result = make('section', 'function-detail-section');
    if (title) result.append(make('h3', '', title));
    return result;
  }

  function action(label, handler) {
    const button = make('button', 'secondary function-detail-action', label);
    button.type = 'button';
    button.addEventListener('click', handler);
    return button;
  }

  function showEvidence(reference) {
    const match = findEvidence(reference);
    if (!match) return;
    byId('function-dialog').close();
    if (match.model) showDialogue(match.row);
    else showEvent(match.row);
  }

  function sourceLabel(kind) {
    return ({
      recorded_config: 'Saved run configuration',
      method_preset: 'Declared method preset',
      observed: 'Observed records',
      unknown: 'Configuration not recorded'
    })[kind] || ui.data?.source?.label || 'Saved configuration and recorded evidence';
  }

  function renderDetail() {
    if (ui.selected?.callId) {
      renderCallDetail();
      return;
    }
    const role = roles().find(item => item.id === ui.selected?.role);
    const root = byId('function-body');
    root.replaceChildren();
    if (!role) {
      byId('function-title').textContent = 'Functional roles';
      root.append(make('p', 'function-empty', 'Select a role to inspect its configuration and records.'));
      return;
    }
    const feature = role.features.find(item => item.id === ui.selected?.feature);
    const selected = feature || role;
    byId('function-dialog').dataset.role = role.id;
    byId('function-dialog').dataset.state = selected.state;
    byId('function-title').textContent = selected.label;
    byId('function-subtitle').textContent = feature ? role.label : 'Functional role · Configuration & evidence';
    const summary = section();
    const status = make('div', 'function-details-summary');
    status.append(make('span', `function-state ${selected.state}`, statusNames[selected.state]));
    for (const implementation of role.implementations) status.append(make('span', 'implementation-chip', implementation));
    summary.append(status, make('p', '', selected.summary || role.summary));
    if (selected.state === 'disabled') summary.append(make('p', 'muted', 'This function is not enabled in the available configuration.'));
    if (selected.state === 'unknown') summary.append(make('p', 'muted', 'The saved data does not establish whether this function is enabled. Missing records do not establish lack of support.'));
    root.append(summary);

    if (!feature) {
      const features = section('Functions in this role');
      const list = make('ul', 'function-detail-list');
      for (const item of role.features) {
        const row = make('li', `function-detail-feature ${item.state}`);
        row.dataset.feature = item.id;
        row.append(make('strong', '', item.label), make('span', `function-state ${item.state}`, statusNames[item.state]));
        if (item.summary) row.append(make('p', '', item.summary));
        if (item.state === 'enabled') row.append(action('Inspect function', () => openRole(role.id, item.id)));
        list.append(row);
      }
      features.append(list);
      root.append(features);
    }

    const candidates = feature ? feature.evidence : role.features.flatMap(item => item.evidence);
    const evidence = [...new Map(candidates.map(item => [`${item.episode_id}:${item.event_id}`, item])).values()];
    const records = section('Recorded evidence');
    if (!evidence.length) {
      records.append(make('p', 'function-empty', selected.state === 'enabled' ?
        'Enabled by configuration. No matching evidence is available in this record window yet.' : 'No matching evidence is available in this record window.'));
    } else {
      const list = make('ul', 'function-evidence-list');
      for (const reference of evidence.slice(0, 24)) {
        const found = findEvidence(reference);
        const row = make('li');
        const title = found ? (found.model ? dialogueTitle(found.row) : getView(found.row).title) : reference.title || reference.event_id;
        const button = action(title, () => showEvidence(reference));
        button.disabled = !found;
        button.title = found ? 'Open the recorded interaction' : 'This event is outside the currently loaded history window';
        row.append(button, make('small', 'muted', `${reference.category || 'Record'} · ${reference.episode_id || 'Trajectory not recorded'}${!found ? ' · Outside loaded window' : ''}`));
        list.append(row);
      }
      records.append(list);
      if (evidence.length > 24) records.append(make('p', 'muted', `${evidence.length} references available; showing the first 24.`));
    }
    records.append(make('p', 'function-caption', 'Evidence links open the existing LLM, Policy, or event detail view. Execution completion is separate from task success.'));
    root.append(records);

    if (role.id === 'context' && llmState.items.length) {
      const context = section('Model context');
      context.append(make('p', '', 'Inspect the actual input, retained image sources, output and feedback of the latest loaded model interaction.'));
      context.append(action('Inspect latest model input', () => {
        byId('function-dialog').close();
        showDialogue(llmState.items.at(-1));
      }));
      root.append(context);
    }
    if (role.id === 'evaluation') {
      const result = section('Current recorded result');
      const facts = make('dl', 'detail-meta');
      for (const [label, value] of [
          ['Execution', byId('execution').textContent],
          ['Task outcome', byId('verdict').textContent],
          ['Loaded model interactions', llmState.items.length],
          ['Loaded policy interactions', state.events.policy.length]
        ]) {
        facts.append(make('dt', '', label), make('dd', '', String(value)));
      }
      result.append(facts, make('p', 'function-caption', 'Interaction counts refer to the loaded window. Per-call and session usage remain separate in the LLM module.'));
      root.append(result);
    }
    if (['execution', 'orchestration'].includes(role.id) && (!byId('cells').hidden || !byId('method-state').hidden)) {
      const product = section('Execution & planning evidence');
      product.append(action('Open saved execution evidence', () => {
        byId('function-dialog').close();
        const container = byId('supporting-evidence');
        if (container) {
          container.open = true;
          container.scrollIntoView({
            behavior: 'smooth',
            block: 'start'
          });
        }
      }));
      root.append(product);
    }

    const sources = section('Configuration source');
    sources.append(make('p', '', sourceLabel(ui.data?.source?.kind)));
    if (ui.data?.source?.kind === 'method_preset') sources.append(make('p', 'function-caption', 'The named method preset is a fallback reference. It does not prove every runtime override was saved.'));
    const refs = [...new Set([...(feature ? feature.sources : []), ...role.sources])];
    if (refs.length) {
      const details = make('details', 'function-source-details');
      details.append(make('summary', '', 'Configuration references'));
      const list = make('ul');
      refs.slice(0, 20).forEach(ref => list.append(make('li', '', typeof ref === 'string' ? ref : JSON.stringify(ref))));
      details.append(list);
      sources.append(details);
    }
    if (ui.data?.evidence_scope || ui.data?.errors?.length || ui.error) {
      const details = make('details', 'function-source-details');
      details.append(make('summary', '', 'Reading scope & notices'), make('pre', '', JSON.stringify({
        scope: ui.data?.evidence_scope,
        errors: ui.data?.errors || [],
        ...(ui.error ? {
          error: ui.error
        } : {})
      }, null, 2)));
      sources.append(details);
    }
    root.append(sources);
  }

  function openRole(role, feature = null) {
    ui.selected = {
      role,
      feature
    };
    renderDetail();
    if (!byId('function-dialog').open) byId('function-dialog').showModal();
  }

  function openCall(role, callId) {
    ui.selected = {
      role,
      callId
    };
    ui.detailSignature = '';
    renderDetail();
    if (!byId('function-dialog').open) byId('function-dialog').showModal();
  }

  function renderCallDetail() {
    const role = roles().find(item => item.id === ui.selected?.role);
    const row = array(ui.streams[ui.selected?.role]).find(item => item.id === ui.selected.callId);
    const signature = JSON.stringify([ui.context, row]);
    if (signature === ui.detailSignature) return;
    ui.detailSignature = signature;
    const dialog = byId('function-dialog');
    const scroll = dialog.scrollTop;
    dialog.dataset.role = role?.id || '';
    dialog.dataset.state = role?.state || 'unknown';
    byId('function-title').textContent = row?.title || 'Interaction outside loaded history';
    byId('function-subtitle').textContent = `${role?.label || 'Module'} · Input / Output`;
    const root = byId('function-body');
    root.replaceChildren();
    if (!row) {
      root.append(make('p', 'function-empty', 'This interaction is no longer in the loaded history window.'));
      return;
    }
    const meta = make('dl', 'detail-meta');
    for (const [label, value] of [
        ['Status', row.status],
        ['Time', date(row.timestamp)],
        ['Source', row.sourceLabel],
        ['Trajectory', row.episode_id],
        ['Duration', typeof row.duration_ms === 'number' ? `${(row.duration_ms / 1000).toFixed(2)}s` : undefined]
      ]) {
      if (value !== undefined && value !== '') meta.append(make('dt', '', label), make('dd', '', String(value)));
    }
    root.append(meta);
    for (const [label, value] of [
        ['Input', row.input],
        ['Output', row.output]
      ]) {
      if (value !== undefined) root.append(renderPolicyContent(value, state.key, {
        label
      }));
      else {
        const missing = section(label);
        missing.append(make('p', 'function-empty', label === 'Output' && row.status === 'Running' ? 'Awaiting response. Output appears when this call returns.' : `${label} was not saved in this record. No payload is inferred from adjacent calls.`));
        root.append(missing);
      }
    }
    if (row.error !== undefined && row.error !== null) root.append(renderPolicyContent(row.error, state.key, {
      label: 'Call failed'
    }));
    if (row.event?.interaction) root.append(action('Open full model interaction', () => {
      dialog.close();
      showDialogue(row.event);
    }));
    root.append(action('Inspect module configuration', () => openRole(role.id)));
    const sources = make('details', 'function-source-details');
    sources.append(make('summary', '', 'Source records'), renderValue(row.sources, 'Recorded events', state.key, 3, true));
    root.append(sources);
    dialog.scrollTop = scroll;
  }

  function tick() {
    const context = currentContext();
    if (context !== ui.context) {
      ui.context = context;
      ui.generation++;
      ui.data = null;
      ui.error = '';
      ui.selected = null;
      ui.streams = {};
      ui.streamKey = '';
      ui.detailSignature = '';
      ui.loading = false;
      ui.lastFetch = 0;
      byId('function-dialog').close();
      render();
      if (context) void refresh(true);
    } else if (context && !state.paused && !document.hidden) {
      const finishedLoading = ui.wasMore && !state.more;
      if (finishedLoading || Date.now() - ui.lastFetch > 15000) void refresh(finishedLoading);
    }
    if (context) updateStreams();
    ui.wasMore = typeof state !== 'undefined' && Boolean(state.more);
  }

  byId('function-close').addEventListener('click', () => byId('function-dialog').close());
  byId('functional-refresh')?.addEventListener('click', () => void refresh(true));
  byId('function-dialog').addEventListener('click', event => {
    if (event.target === byId('function-dialog')) {
      const rect = byId('function-dialog').getBoundingClientRect();
      if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) byId('function-dialog').close();
    }
  });
  new ResizeObserver(() => requestAnimationFrame(sizeActivity)).observe(byId('functional-overview'));
  render();
  tick();
  setInterval(tick, 400);
})();
