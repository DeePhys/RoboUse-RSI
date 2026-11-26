'use strict';
const $ = id => document.getElementById(id);
const categories = {
  llm: {
    name: 'LLM',
    sub: 'Messages, responses & token usage',
    icon: '✳'
  },
  policy: {
    name: 'Policy',
    sub: 'Observations & predicted actions',
    icon: '⌁'
  },
  benchmark: {
    name: 'Benchmark',
    sub: 'Observations, actions & task outcomes',
    icon: '◇'
  },
  runtime: {
    name: 'Runtime',
    sub: 'Orchestration, memory & interventions',
    icon: '⇄'
  },
};
const panelCategories = ['llm', 'policy'];
const state = {
  runs: [],
  key: null,
  episode: '',
  cursor: '',
  events: {},
  counts: {},
  paused: false,
  generation: 0,
  selected: null,
  lastSequence: -1,
  timer: null,
  search: '',
  role: '',
  error: '',
  listError: '',
  directoryErrors: 0,
  more: false
};
const statusLabels = {
  running: 'Running',
  completed: 'Finished',
  error: 'Execution error',
  budget_exhausted: 'Budget exhausted',
  interrupted: 'Interrupted',
  incomplete: 'Incomplete',
  not_started: 'Not started'
};
const llmState = {
  cursor: '',
  items: [],
  sessions: [],
  truncated: false
};
const cellState = {
  selected: null,
  signature: ''
};
const viewState = {
  presentations: new Map(),
  models: new Map(),
  observations: new Map(),
  frame: null,
  latest: false,
  position: null,
  publishedPosition: '',
  sceneFrames: [],
  scrubbing: null
};
const roleNames = {
  operator: 'Planning',
  planner: 'Planning',
  screen: 'Screening',
  judge: 'Judgment',
  expert: 'Expert',
  vla: 'VLA',
  policy: 'Policy',
  environment: 'Environment',
  executor: 'Execution',
  primitives: 'Primitives'
};
const typeLabels = {
  'call.started': 'Call started',
  'call.completed': 'Call completed',
  'call.failed': 'Call failed'
};

function node(tag, cls, text) {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (text !== undefined) el.textContent = text;
  return el;
}

const timeFormatter = new Intl.DateTimeFormat('en-US', {
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hour12: false
});
const dateFormatter = new Intl.DateTimeFormat('en-US', {
  month: 'short',
  day: 'numeric',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false
});
const dayFormatter = new Intl.DateTimeFormat('en-US', {
  month: 'short',
  day: 'numeric',
  year: 'numeric'
});

function time(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '—' : timeFormatter.format(date);
}

function date(value) {
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? '—' : dateFormatter.format(d);
}

function recordingDay(value) {
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return 'Date unavailable';
  return dayFormatter.format(d);
}

function taskTitle(manifest) {
  const task = manifest.experiment?.task;
  if (typeof task !== 'string' || !task.trim()) return manifest.name || state.key;
  const title = task.replace(/_+/g, ' ').replace(/\s+/g, ' ').trim();
  return title ? title.charAt(0).toUpperCase() + title.slice(1) : manifest.name || state.key;
}

function methodTitle(manifest) {
  const source = manifest.experiment?.method ?? manifest.method;
  const name = typeof source === 'object' && source !== null ? source.name : source;
  if (typeof name !== 'string' || !name.trim()) return 'Method not recorded';
  const labels = {
    roboprobe: 'RoboProbe',
    roboicl: 'RoboICL',
    icl: 'RoboICL',
    pyrualean: 'PyRUA-Lean',
    hexashell: 'HexaShell',
    harnessvla: 'HarnessVLA',
    rpent: 'HarnessVLA',
    emerge: 'EMERGE-Policy',
    emergepolicy: 'EMERGE-Policy',
    spotter: 'Spotter',
    windowsupervision: 'Spotter',
    supervisedpolicy: 'Spotter',
    embodiedevo: 'EmbodiedEVO',
    direct: 'Direct'
  };
  return labels[name.toLowerCase().replace(/[\s_-]+/g, '')] || name.trim();
}

function updateHeading(manifest) {
  const title = taskTitle(manifest);
  const benchmark = typeof manifest.experiment?.benchmark === 'string' ? manifest.experiment.benchmark.trim() : '';
  const benchmarkNames = {
    robodojo: 'RoboDojo',
    robocasa: 'RoboCasa',
    robocasa365: 'RoboCasa365',
    robotwin: 'RoboTwin',
    libero: 'LIBERO'
  };
  $('run-benchmark').textContent = benchmarkNames[benchmark.toLowerCase()] || benchmark;
  $('run-benchmark').hidden = !benchmark;
  $('run-title').textContent = title;
  $('run-title').title = state.key;
  $('run-identifier').textContent = methodTitle(manifest);
  $('run-identifier').hidden = false;
}

function fileURL(run, path) {
  return '/api/file?' + new URLSearchParams({
    run,
    path
  });
}
async function api(path, params = {}) {
  const response = await fetch(path + '?' + new URLSearchParams(params), {
    signal: AbortSignal.timeout(12000)
  });
  const value = await response.json();
  if (!response.ok) throw new Error(value.error || `HTTP ${response.status}`);
  return value;
}

function connection(ok) {
  $('connection').className = 'connection ' + (ok ? 'online' : 'offline');
  $('connection').textContent = ok ? (state.paused ? 'Updates paused · Experiments continue' : 'Logs connected') : 'Disconnected · Retrying';
}

function notices() {
  const warning = state.directoryErrors > 0 && state.listError;
  $('notice').hidden = !warning;
  $('notice-summary').textContent = `${state.directoryErrors} ${state.directoryErrors === 1 ? 'recording needs' : 'recordings need'} attention`;
  $('notice-details').textContent = warning || '';
  if (!warning) $('notice').open = false;
  const errors = [!state.directoryErrors ? state.listError : '', state.error].filter(Boolean);
  $('connection-error').hidden = !errors.length;
  $('connection-error').textContent = errors.join(' · ');
}
for (const key of Object.keys(categories)) state.events[key] = [];
for (const key of panelCategories) {
  const spec = categories[key];
  const panel = node('section', 'panel ' + key);
  panel.setAttribute('aria-label', spec.name + ' logs');
  const header = node('div', 'panel-header'),
    title = node('div', 'panel-name');
  title.append(node('span', 'category-icon', spec.icon));
  const name = node('div', '', spec.name);
  name.append(node('small', '', spec.sub));
  title.append(name);
  const count = node('span', 'panel-count', '0');
  count.id = key + '-count';
  header.append(title, count);
  const body = node('div', 'log-body');
  body.id = key + '-events';
  body.addEventListener('wheel', event => {
    if (event.deltaY < 0) $('follow').checked = false;
  }, {
    passive: true
  });
  panel.append(header);
  if (key === 'llm') {
    const usage = node('div', 'session-usage');
    usage.id = 'llm-usage';
    panel.append(usage);
  }
  panel.append(body);
  $('panels').append(panel);
}

function drawRuns() {
  const query = $('run-search').value.trim().toLowerCase();
  const runs = state.runs.filter(run => [run.key, run.manifest.name, taskTitle(run.manifest)].join(' ').toLowerCase().includes(query));
  $('run-count').textContent = state.runs.length;
  const signature = JSON.stringify([state.key, query, runs.map(run => [run.key, run.manifest.name, run.manifest.created_at, run.manifest.experiment?.seed, run.result?.execution?.status])]);
  if ($('runs').dataset.signature === signature) return;
  const focused = document.activeElement?.closest('.run-item')?.dataset.key;
  const scrollTop = $('runs').scrollTop,
    scrollLeft = $('runs').scrollLeft;
  $('runs').dataset.signature = signature;
  $('runs').replaceChildren();
  const groups = new Map();
  for (const run of runs) {
    const day = recordingDay(run.manifest.created_at);
    if (!groups.has(day)) {
      const group = node('section', 'run-group');
      group.append(node('h3', 'run-day', day));
      groups.set(day, group);
      $('runs').append(group);
    }
    const b = node('button', 'run-item' + (run.key === state.key ? ' active' : ''));
    const created = new Date(run.manifest.created_at);
    const clock = Number.isNaN(created.getTime()) ? 'Time unavailable' : created.toLocaleTimeString('en-US', {
      hour: '2-digit',
      minute: '2-digit',
      hour12: false
    });
    b.append(node('strong', '', run.manifest.name), node('small', '', clock + (run.manifest.experiment?.seed != null ? ` · seed ${run.manifest.experiment.seed}` : '')));
    const s = run.result?.execution?.status;
    const status = statusLabels[s] || s || 'Awaiting records';
    if (s !== 'completed') b.append(node('span', 'run-state status-' + (s || 'unknown'), status));
    b.dataset.key = run.key;
    if (run.key === state.key) b.setAttribute('aria-current', 'true');
    b.setAttribute('aria-label', `${run.manifest.name} · ${date(run.manifest.created_at)} · ${status}`);
    b.title = `${run.key} · ${status}`;
    b.addEventListener('click', () => selectRun(run.key));
    groups.get(day).append(b);
  }
  if (!runs.length) $('runs').append(node('p', 'muted', query ? 'No matching experiments.' : 'No experiments yet. Recorded runs will appear here automatically.'));
  if (focused)[...$('runs').querySelectorAll('.run-item')].find(button => button.dataset.key === focused)?.focus({
    preventScroll: true
  });
  $('runs').scrollTop = scrollTop;
  $('runs').scrollLeft = scrollLeft;
}
async function refreshRuns() {
  try {
    const data = await api('/api/runs');
    state.runs = data.runs;
    state.directoryErrors = data.errors.length;
    $('root').textContent = data.root;
    $('root').title = data.root;
    state.listError = data.errors.length ? `${data.errors.length} experiment ${data.errors.length === 1 ? 'directory' : 'directories'} could not be read: ${data.errors[0].error}` : '';
    drawRuns();
    notices();
    if (!state.key && state.runs.length) {
      const requested = new URLSearchParams(location.search).get('run');
      if (requested && !state.runs.some(r => r.key === requested)) {
        $('run-title').textContent = 'Waiting for the requested experiment';
        $('run-identifier').hidden = true;
        $('run-subtitle').textContent = requested + ' · Records will appear automatically';
      } else {
        selectRun(requested || state.runs[0].key);
      }
    }
    if (!state.key) connection(true);
  } catch (error) {
    state.directoryErrors = 0;
    state.listError = error.message;
    notices();
    connection(false);
  }
}

function resetStream() {
  cellState.selected = null;
  cellState.signature = '';
  $('cells').hidden = true;
  $('method-state').hidden = true;
  $('method-state').replaceChildren();
  llmState.cursor = '';
  llmState.items = [];
  llmState.sessions = [];
  llmState.truncated = false;
  viewState.presentations.clear();
  viewState.models.clear();
  viewState.observations.clear();
  viewState.frame = null;
  viewState.latest = false;
  viewState.position = null;
  viewState.publishedPosition = '';
  viewState.sceneFrames = [];
  viewState.scrubbing = null;
  drawScene();
  state.generation++;
  state.cursor = '';
  state.lastSequence = -1;
  state.counts = {};
  state.more = false;
  state.executionStatus = null;
  state.episodeStatuses = {};
  for (const key of Object.keys(categories)) state.events[key] = [];
  state.error = '';
  $('last-event').textContent = '—';
  $('total').textContent = '0';
  $('role').replaceChildren(new Option('All roles', ''));
  state.role = '';
  updateFilters();
  state.selected = null;
  $('detail-dialog').close();
  drawPanels();
  notices();
  clearTimeout(state.timer);
  document.dispatchEvent(new Event('rsi:records-updated'));
  state.timer = setTimeout(poll, 0);
}

function selectRun(key) {
  state.key = key;
  state.episode = '';
  $('episode').replaceChildren(new Option('All trajectories', ''));
  state.search = '';
  $('event-search').value = '';
  resetStream();
  drawRuns();
  const run = state.runs.find(r => r.key === key);
  updateHeading(run?.manifest || {
    name: key
  });
  $('run-subtitle').textContent = 'Loading recording…';
  $('media-button').disabled = false;
  history.replaceState(null, '', '?' + new URLSearchParams({
    run: key
  }));
  $('execution').textContent = 'Loading';
  $('verdict').textContent = 'Not evaluated';
  $('recording-status').textContent = '';
  $('recording-status').hidden = true;
}

function updateOverview(data) {
  const options = data.manifest.episodes || [];
  if (JSON.stringify([...$('episode').options].slice(1).map(o => o.value)) !== JSON.stringify(options)) {
    $('episode').replaceChildren(new Option('All trajectories', ''), ...options.map((id, index) => new Option(`Trajectory ${index + 1}`, id)));
    $('episode').value = state.episode;
  }
  const result = state.episode ? data.episodes.find(e => e.episode_id === state.episode) || {} : data.result;
  const execution = result.execution?.status;
  state.executionStatus = execution;
  state.episodeStatuses = Object.fromEntries(data.episodes.map(episode => [episode.episode_id, episode.execution?.status]));
  $('execution').textContent = statusLabels[execution] || execution || 'Awaiting records';
  $('execution').className = execution === 'error' ? 'negative' : execution === 'running' ? 'positive' : '';
  const success = result.task?.success;
  $('verdict').textContent = success === true ? (!state.episode && options.length > 1 ? 'At least one succeeded' : 'Succeeded') : success === false ? 'Unsuccessful' : 'Not evaluated';
  $('verdict').className = success === true ? 'positive' : success === false ? 'negative' : '';
  $('run-subtitle').textContent = `${date(data.manifest.created_at)}${data.manifest.experiment?.seed != null ? ` · seed ${data.manifest.experiment.seed}` : ''} · ${options.length} ${options.length === 1 ? 'trajectory' : 'trajectories'}`;
  updateHeading(data.manifest);
  const recording = data.manifest.recording || {};
  const storageErrors = [];
  if (recording.finalization_error) storageErrors.push(`Dataset export failed; original interaction logs preserved: ${recording.finalization_error}`);
  if (recording.media_export?.status === 'error') storageErrors.push(`Video preview export failed: ${recording.media_export.reason || 'No reason recorded'}`);
  $('recording-status').textContent = storageErrors.join('; ');
  $('recording-status').hidden = storageErrors.length === 0;
  $('total').textContent = Object.values(state.counts).reduce((a, b) => a + b, 0).toLocaleString();
  const run = state.runs.find(r => r.key === state.key);
  if (run) run.result = data.result;
}
async function poll() {
  const generation = state.generation;
  if (state.inflight === generation) return;
  state.inflight = generation;
  try {
    if (!state.key || state.paused) return;
    const params = {
      run: state.key
    };
    if (state.episode) params.episode = state.episode;
    if (state.cursor) params.cursor = state.cursor;
    if (state.more) params.batch = 'history';
    // The model window is independent of event pagination. Fetch it in parallel
    // on entry, then resume its live polling after the history backlog is read.
    const readDialogues = !state.more || !llmState.cursor;
    const [data, dialogues] = await Promise.all([
      api('/api/events', params),
      readDialogues ? api('/api/llm', {
        run: state.key,
        ...(state.episode ? {
          episode: state.episode
        } : {}),
        ...(llmState.cursor ? {
          cursor: llmState.cursor
        } : {})
      }) : Promise.resolve({
        unchanged: true
      })
    ]);
    if (generation !== state.generation || state.paused) return;
    if (!dialogues.unchanged) {
      llmState.cursor = dialogues.cursor;
      llmState.items = dialogues.items;
      llmState.sessions = dialogues.sessions;
      llmState.truncated = dialogues.truncated;
      if (state.selected?.interaction && $('detail-dialog').open) {
        const selected = llmState.items.find(item => item.event_id === state.selected.event_id);
        if (!selected) {
          $('detail-dialog').close();
          state.selected = null;
        } else if (JSON.stringify(selected.interaction) !== JSON.stringify(state.selected.interaction)) showDialogue(selected, true);
      }
    }
    state.cursor = data.cursor;
    state.counts = data.counts;
    state.more = data.more;
    for (const reset of data.resets) {
      state.events[reset.category] = state.events[reset.category].filter(e => e.episode_id !== reset.episode_id);
      if (reset.category === 'benchmark') {
        if (viewState.scrubbing?.some(frame => frame.event.episode_id === reset.episode_id)) viewState.scrubbing = null;
        for (const [key, frame] of viewState.observations)
          if (frame.event.episode_id === reset.episode_id) viewState.observations.delete(key);
      }
    }
    for (const [id, view] of Object.entries(data.presentations || {})) viewState.presentations.set(id, view);
    for (const event of data.events) {
      const view = getView(event);
      if (view.model && event.operation_id) viewState.models.set(event.operation_id, view.model);
      for (const observation of view.observations || (view.observation ? [view] : [])) {
        if (!observation.images?.length) continue;
        const identity = event.episode_id + ':' + observation.step;
        storeObservation({
          identity,
          event,
          view: observation
        });
      }
      if (!state.events[event.category]) continue;
      state.events[event.category].push(event);
      if (event.sequence >= state.lastSequence) {
        state.lastSequence = event.sequence;
        $('last-event').textContent = time(event.timestamp);
      }
    }
    state.events.policy = groupPolicyCalls(state.events.policy, event => viewState.presentations.get(event.event_id) || {
      title: event.data?.operation || event.event,
      status: typeLabels[event.event],
      images: []
    });
    for (const key of Object.keys(categories)) {
      state.events[key].sort((a, b) => a.sequence - b.sequence);
      state.events[key] = state.events[key].slice(-600);
    }
    if (state.selected?.policyCall && $('detail-dialog').open) {
      const selected = state.events.policy.find(event => event.event_id === state.selected.event_id);
      if (!selected) {
        $('detail-dialog').close();
        state.selected = null;
      } else if (JSON.stringify(selected) !== JSON.stringify(state.selected)) showEvent(selected, true);
    }
    const roles = [...new Set([...llmState.items, ...state.events.policy].map(e => e.role).filter(Boolean))].sort();
    for (const role of roles)
      if (![...$('role').options].some(o => o.value === role)) $('role').add(new Option(roleNames[role] || role, role));
    updateOverview(data);
    drawMethodState(data.method_state);
    if (data.events.length || data.resets.length || !dialogues.unchanged) {
      drawPanels({
        llm: !dialogues.unchanged
      });
      drawScene();
      drawCells();
    }
    const retained = new Set(Object.values(state.events).flatMap(events => events.flatMap(e => (e.policyCall?.sources || [e]).map(source => source.event_id))));
    for (const id of viewState.presentations.keys())
      if (!retained.has(id)) viewState.presentations.delete(id);
    if (viewState.models.size > 5000) viewState.models.delete(viewState.models.keys().next().value);
    state.error = dialogues.errors?.length ? `Could not read model interactions: ${dialogues.errors[0]}` : data.errors.length ? `${data.errors.length} log entries could not be read: ${data.errors[0].stream} @ ${data.errors[0].offset}: ${data.errors[0].error}` : '';
    notices();
    connection(true);
    $('sync-time').textContent = `${data.more ? 'Loading history · ' : 'Synced · '}${time(Date.now())}`;
    document.dispatchEvent(new CustomEvent('rsi:records-updated', {
      detail: {
        events: data.events,
        resets: data.resets
      }
    }));
  } catch (error) {
    if (generation === state.generation) {
      state.error = error.message;
      notices();
      connection(false);
    }
  } finally {
    if (state.inflight === generation) state.inflight = null;
    if (generation === state.generation) {
      clearTimeout(state.timer);
      state.timer = setTimeout(poll, state.more && !state.paused ? 80 : 1000);
    }
  }
}

function tokenText(usage) {
  if (!usage) return 'Usage not reported';
  return [
    ['input_tokens', 'Input'],
    ['output_tokens', 'Output'],
    ['cached_input_tokens', 'Cached input']
  ].filter(([key]) => typeof usage[key] === 'number').map(([key, label]) => `${label} ${usage[key].toLocaleString()}`).join(' · ') + ' tokens';
}

function dialogueTitle(event) {
  const view = event.interaction;
  return Number.isInteger(view.turn) && view.turn > 0 ? `Call ${view.turn} · ${view.title}` : view.title;
}

function dialoguePreview(value, input = false) {
  if (value === null || value === undefined) return input ? 'Input not recorded' : 'Awaiting model response';
  if (typeof value === 'string') return value.slice(0, 160);
  if (value.artifact_ref) return 'Full content saved. Select to inspect.';
  if (Array.isArray(value.public_events)) {
    const latest = [...value.public_events].reverse().find(e => e.item?.text || e.item?.command);
    const item = latest?.item;
    return item ? (item.text || item.command).slice(0, 160) : `${value.public_events.length} session events received`;
  }
  if (value.start) return 'Task instructions, tools & initial observations';
  if (Array.isArray(value.feedback)) return value.feedback.length ? `${value.feedback.length} new tool results · Continuing session` : 'Continuing session';
  if (value.kind === 'call') return 'Tool request · ' + (value.calls?.map(call => call.name || call.function?.name || 'Tool').join(', ') || value.name || 'Tool');
  if (typeof value.text === 'string') return value.text.slice(0, 160);
  if (typeof value.content === 'string') return value.content.slice(0, 160);
  if (value.messages) return `${value.messages.length} ordered messages`;
  return input ? 'Structured input · Select for full details' : 'Structured response · Select for full details';
}

function drawDialogues() {
  const box = $('llm-events'),
    scroll = box.scrollTop,
    rows = llmState.items.filter(matches);
  $('llm-count').textContent = `${llmState.truncated ? 'Current window · ' : ''}${rows.length} interactions`;
  $('llm-count').title = `${state.counts.llm || 0} source events loaded`;
  const usage = $('llm-usage');
  usage.replaceChildren();
  for (const [index, session] of llmState.sessions.entries()) {
    if (!session.usage) continue;
    const text = (llmState.sessions.length > 1 ? `Session ${index+1} total · ` : 'Session total · ') + tokenText(session.usage);
    usage.append(node('p', '', text));
  }
  if (llmState.sessions.some(s => s.usage)) usage.append(node('small', '', 'Usage is reported per session, not per tool decision.'));
  if (llmState.truncated) {
    const notice = node('small', 'history-window-notice', 'Showing recent interactions. Earlier history is not loaded; the first item may not be call 1.');
    notice.title = 'Limited to 600 source events or 8 MiB. Call numbers follow the original records.';
    usage.append(notice);
  }
  usage.hidden = !usage.childNodes.length;
  box.replaceChildren();
  if (!rows.length) box.append(node('div', 'empty', state.search || state.role ? 'No matching interactions' : 'Awaiting model interactions'));
  for (const event of rows) {
    const view = event.interaction;
    const button = node('button', 'event dialogue' + (state.selected?.event_id === event.event_id ? ' selected' : ''));
    const top = node('div', 'event-top');
    top.append(node('time', '', time(event.timestamp)), node('span', 'event-name', dialogueTitle(event)), node('span', 'event-type' + (view.status === 'Failed' ? ' failed' : ''), view.status));
    button.append(top);
    for (const [label, value] of [
        ['Model input', dialoguePreview(view.input, true)],
        ['Model output', dialoguePreview(view.output)]
      ]) {
      const line = node('div', 'dialogue-preview');
      line.append(node('span', '', label), node('span', '', value));
      button.append(line);
    }
    const bottom = node('div', 'event-bottom');
    if (view.role) bottom.append(node('span', 'role-tag', view.role));
    if (Number.isInteger(view.step)) bottom.append(node('span', 'role-tag', `step ${view.step}`));
    bottom.append(node('span', 'event-preview', [view.model, view.native ? 'See session token usage' : tokenText(view.usage)].filter(Boolean).join(' · ')));
    if (typeof view.duration_ms === 'number') bottom.append(node('span', '', (view.duration_ms / 1000).toFixed(2) + 's'));
    button.append(bottom);
    button.addEventListener('click', () => showDialogue(event));
    box.append(button);
  }
  box.scrollTop = $('follow').checked ? box.scrollHeight : scroll;
}

function showDialogue(event, refresh = false) {
  const oldScroll = $('detail-dialog').scrollTop,
    developerOpen = $('developer-details').open;
  state.selected = event;
  const view = event.interaction,
    run = state.key;
  $('detail-category').textContent = 'LLM · Full interaction';
  $('detail-title').textContent = dialogueTitle(event);
  const meta = $('detail-meta');
  meta.replaceChildren();
  for (const [label, value] of [
      ['Time', date(event.timestamp)],
      ['Trajectory', event.episode_id],
      ['Control step', view.step],
      ['Role', view.role],
      ['Model', view.model],
      ['Status', view.status],
      ['Duration', typeof view.duration_ms === 'number' ? (view.duration_ms / 1000).toFixed(2) + 's' : null],
      ['Token', view.native ? 'Session total; cannot attribute usage to this call' : tokenText(view.usage)]
    ])
    if (value != null) meta.append(node('dt', '', label), node('dd', '', value));
  const body = $('detail-body');
  body.replaceChildren();
  if (view.note) body.append(node('p', 'event-explanation', view.note));
  const outputLabel = view.output?.kind === 'call' || view.output?.type === 'function_call' || view.output?.type === 'tool_use' || view.output?.tool_calls?.length ? 'Model output: tool calls' : 'Model output';
  for (const [label, value] of [
      ['Model input', view.input],
      [outputLabel, view.output]
    ]) {
    const section = node('section', 'dialogue-section');
    section.append(node('h3', '', label));
    section.append(value == null ? node('p', 'muted', label === 'Model input' ? 'No input was saved in this record.' : view.status === 'Awaiting response' ? 'Awaiting a model response. This record updates when it arrives.' : 'No model response recorded.') : renderLLMContent(value, run, label, label === 'Model input' ? {
      imageContext: view.input_image_context || []
    } : {}));
    body.append(section);
  }
  if (view.messages.length) {
    const section = node('section', 'dialogue-section');
    section.append(node('h3', '', 'Model notes'), renderLLMContent(view.messages, run, 'Model notes'));
    body.append(section);
  }
  if (view.feedback.length) {
    const section = node('section', 'dialogue-section');
    section.append(node('h3', '', 'Tool results: execution feedback'), node('p', 'muted', 'Execution results returned by the tools. The model output above contains the tool requests.'), renderLLMContent(view.feedback, run, 'Tool results'));
    body.append(section);
  }
  if (view.error) body.append(node('p', 'negative', view.error));
  const session = llmState.sessions.find(s => s.session_id === view.session && s.episode_id === event.episode_id);
  if (session?.usage) body.append(node('p', 'session-total', 'Session total · ' + tokenText(session.usage)));
  $('developer-details').open = false;
  $('developer-body').replaceChildren(renderValue({
    interaction_events: view.sources,
    session_events: session?.events || []
  }, 'Source events', run, 3, true));
  $('related').disabled = !event.operation_id;
  $('copy-event').textContent = 'Copy related events as JSON';
  if (!refresh) $('detail-dialog').showModal();
  else {
    $('detail-dialog').scrollTop = oldScroll;
    $('developer-details').open = developerOpen;
  }
  drawPanels();
}

function getView(event) {
  if (event.policyCall) return event.policyCall.view;
  if (event.interaction) return {
    ...event.interaction,
    images: []
  };
  const view = viewState.presentations.get(event.event_id) || {
    title: event.data?.operation || event.event,
    status: typeLabels[event.event] || 'Record',
    images: []
  };
  return {
    ...view,
    role: view.role || roleNames[event.role] || event.role,
    model: view.model || viewState.models.get(event.operation_id)
  };
}
const cameraNames = {
  overview: 'Head camera',
  cam_head: 'Head camera',
  left_hand: 'Left wrist camera',
  cam_left_wrist: 'Left wrist camera',
  right_hand: 'Right wrist camera',
  cam_right_wrist: 'Right wrist camera',
  montage: 'Camera montage'
};

function imageURL(item, run) {
  if (item.reference.robot_ref) return '/api/robot-image?' + new URLSearchParams({
    run,
    dataset: item.reference.robot_ref,
    frame: item.reference.frame,
    feature: item.reference.feature
  });
  return '/api/image?' + new URLSearchParams({
    run,
    path: item.reference.artifact_ref,
    sha256: item.reference.sha256,
    encoding: item.encoding || 'raster'
  });
}

function imageTile(item, run, {
  loading = 'lazy'
} = {}) {
  const figure = node('figure', 'image-tile'),
    button = node('button', 'image-open'),
    image = node('img');
  const label = cameraNames[item.label] || item.label || 'Observation image';
  image.alt = label;
  image.loading = loading;
  image.src = imageURL(item, run);
  button.setAttribute('aria-label', 'Enlarge ' + label);
  const inspect = node('span', 'image-inspect', 'Inspect image');
  inspect.setAttribute('aria-hidden', 'true');
  const error = node('span', 'image-load-error', 'Image unavailable');
  error.hidden = true;
  image.addEventListener('error', () => {
    error.hidden = false;
    image.hidden = true;
  });
  button.append(image, error, inspect);
  figure.append(button, node('figcaption', '', label));
  button.addEventListener('click', () => {
    $('image-title').textContent = label;
    $('full-image').alt = label;
    $('image-error').hidden = true;
    $('full-image').src = image.src;
    $('image-dialog').showModal();
  });
  return figure;
}
$('full-image').addEventListener('error', () => {
  $('image-error').hidden = false;
});

function storeObservation({
  identity,
  event,
  view
}) {
  // The timeline needs every recorded frame, independently of the recent-event
  // window. Keep only ordering metadata and image references, not event payloads.
  const previous = viewState.observations.get(identity);
  const order = previous && (Date.parse(event.timestamp) - Date.parse(previous.event.timestamp) ||
    event.sequence - previous.event.sequence);
  // A later transition repeats its before image. It must not move the original
  // observation forward in time, or decision/execute stages become one frame off.
  if (previous && order >= 0) return;
  viewState.observations.set(identity, {
    identity,
    phase: view.phase || 'observation',
    event: {
      episode_id: event.episode_id,
      sequence: event.sequence,
      timestamp: event.timestamp,
      event_id: event.event_id
    },
    view: {
      step: view.step,
      images: view.images
    }
  });
}

function publishScenePosition() {
  const frame = viewState.observations.get(viewState.frame) ||
    viewState.sceneFrames.find(item => item.identity === viewState.frame) || null;
  viewState.publishedPosition = JSON.stringify([state.key, frame?.identity, frame?.event.event_id, viewState.latest]);
  document.dispatchEvent(new CustomEvent('rsi:scene-position', {
    detail: {
      frame,
      follow: viewState.latest
    }
  }));
}

function chooseSceneFrame(identity, follow = false) {
  viewState.position = null;
  viewState.frame = identity;
  viewState.latest = follow;
  drawScene(false);
  publishScenePosition();
}

globalThis.RoboUseScene = {
  getFrames: () => [...viewState.observations.values()],
  getSelected: () => viewState.observations.get(viewState.frame) || null,
  // Failed images are complete too, so one unavailable camera cannot stall
  // playback forever. An empty observation also has nothing left to load.
  isReady: () => [...$('scene-images').querySelectorAll('img')].every(image => image.complete),
  setFrame(frame) {
    const selected = viewState.observations.get(frame?.identity);
    if (!selected) return false;
    viewState.position = null;
    viewState.frame = selected.identity;
    viewState.latest = false;
    viewState.scrubbing = null;
    drawScene(false);
    // Programmatic playback already moved the framework. Mark this camera
    // position as published so a later poll does not masquerade as a user seek.
    viewState.publishedPosition = JSON.stringify([state.key, selected.identity, selected.event.event_id, false]);
    return true;
  },
  setPosition(step, {
    follow = false
  } = {}) {
    const previous = viewState.position;
    if (previous && ['id', 'episode_id', 'timestamp', 'sequence'].every(key => previous[key] === step[key]) &&
      viewState.latest === follow) return;
    viewState.position = step;
    viewState.latest = follow;
    viewState.scrubbing = null;
    drawScene(false);
  }
};

function updateSceneLoading(signature) {
  const images = $('scene-images');
  // A request from a frame we have left must not overwrite the current status.
  if (images.dataset.frame !== signature) return;
  const pending = !RoboUseScene.isReady();
  images.setAttribute('aria-busy', String(pending));
  $('scene-note').textContent = images.dataset.note + (pending ? ' · Loading cameras…' : '');
}

function drawScene(notify = true) {
  const frames = viewState.scrubbing || [...viewState.observations.values()].sort((a, b) =>
    Date.parse(a.event.timestamp) - Date.parse(b.event.timestamp) ||
    String(a.event.episode_id).localeCompare(String(b.event.episode_id)) ||
    a.event.sequence - b.event.sequence || a.view.step - b.view.step);
  viewState.sceneFrames = frames;
  const chooser = $('frame-select');
  const seek = $('frame-seek');
  seek.max = Math.max(0, frames.length - 1);
  seek.disabled = frames.length < 2;
  $('latest-frame').setAttribute('aria-pressed', String(viewState.latest));
  $('latest-frame').textContent = viewState.latest ? 'Pause cameras' : 'Follow latest';
  if (!frames.length) {
    chooser.replaceChildren(new Option('No observations', ''));
    chooser.dataset.frames = '';
    seek.value = 0;
    seek.style.setProperty('--scene-progress', '0%');
    seek.setAttribute('aria-valuetext', 'No observations loaded');
    $('frame-position').textContent = '0 / 0 loaded';
    $('scene-step').textContent = 'Awaiting images';
    $('scene-images').replaceChildren(node('p', 'muted', 'Camera views will appear as observations are recorded.'));
    $('scene-images').dataset.frame = '';
    $('scene-images').setAttribute('aria-busy', 'false');
    $('scene-note').textContent = 'Recorded camera views appear here. Select an image to inspect it.';
    $('previous-frame').disabled = $('next-frame').disabled = true;
    return;
  }
  if (viewState.position && globalThis.RoboUsePlayback) {
    viewState.frame = RoboUsePlayback.frameForStep(frames, viewState.position)?.identity || null;
  } else if (viewState.latest) viewState.frame = frames.at(-1).identity;
  else if (!frames.some(f => f.identity === viewState.frame)) viewState.frame = frames[0].identity;
  const index = frames.findIndex(f => f.identity === viewState.frame),
    selected = frames[index];
  const episodeIds = [...new Set(frames.map(f => f.event.episode_id))];
  const frameKeys = frames.map(f => f.identity).join('\n');
  if (chooser.dataset.frames !== frameKeys) {
    chooser.replaceChildren(...frames.map(f => new Option((episodeIds.length > 1 ? `Trajectory ${episodeIds.indexOf(f.event.episode_id)+1} · ` : '') + `Step ${f.view.step}`, f.identity)));
    chooser.dataset.frames = frameKeys;
  }
  if (!selected) {
    chooser.selectedIndex = -1;
    seek.value = 0;
    seek.style.setProperty('--scene-progress', '0%');
    seek.setAttribute('aria-valuetext', 'No observation recorded yet for this step');
    $('frame-position').textContent = `0 / ${frames.length} loaded`;
    $('scene-step').textContent = 'No observation yet';
    $('scene-note').textContent = 'No observation recorded yet for this trajectory at the selected stage.';
    $('scene-images').replaceChildren(node('p', 'muted', 'No camera frame is available at this point in the recorded flow.'));
    $('scene-images').dataset.frame = '';
    $('scene-images').setAttribute('aria-busy', 'false');
    $('previous-frame').disabled = true;
    $('next-frame').disabled = false;
    return;
  }
  chooser.value = selected.identity;
  seek.value = index;
  seek.style.setProperty('--scene-progress', `${frames.length > 1 ? index / (frames.length - 1) * 100 : 0}%`);
  seek.setAttribute('aria-valuetext', `Observation ${index + 1} of ${frames.length} loaded · ${chooser.selectedOptions[0].textContent}`);
  $('frame-position').textContent = `${index + 1} / ${frames.length} loaded`;
  $('scene-step').textContent = `Step ${selected.view.step}`;
  $('scene-images').dataset.note = `${viewState.latest ? 'Following latest observation' : 'Viewing recorded observation'} · ${time(selected.event.timestamp)}`;
  $('previous-frame').disabled = index === 0;
  $('next-frame').disabled = index === frames.length - 1;
  const signature = state.key + ':' + selected.identity + ':' + selected.event.event_id;
  if ($('scene-images').dataset.frame !== signature) {
    $('scene-images').replaceChildren(...selected.view.images.map(image => imageTile(image, state.key, {
      loading: 'eager'
    })));
    $('scene-images').dataset.frame = signature;
    for (const image of $('scene-images').querySelectorAll('img')) {
      image.addEventListener('load', () => updateSceneLoading(signature), {
        once: true
      });
      image.addEventListener('error', () => updateSceneLoading(signature), {
        once: true
      });
    }
  }
  updateSceneLoading(signature);
  const position = JSON.stringify([state.key, selected.identity, selected.event.event_id, viewState.latest]);
  if (notify && !viewState.position && position !== viewState.publishedPosition) publishScenePosition();
}

function beginSceneScrub() {
  if ($('frame-seek').disabled || viewState.scrubbing) return;
  viewState.scrubbing = viewState.sceneFrames.slice();
  chooseSceneFrame(viewState.frame);
}

function endSceneScrub() {
  if (!viewState.scrubbing) return;
  viewState.scrubbing = null;
  drawScene();
}
$('frame-seek').addEventListener('pointerdown', beginSceneScrub);
$('frame-seek').addEventListener('input', () => {
  const selected = viewState.sceneFrames[Number($('frame-seek').value)];
  if (!selected) return;
  chooseSceneFrame(selected.identity);
});
$('frame-seek').addEventListener('keydown', event => {
  if (['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End', 'PageUp', 'PageDown'].includes(event.key)) beginSceneScrub();
});
$('frame-seek').addEventListener('keyup', endSceneScrub);
$('frame-seek').addEventListener('change', endSceneScrub);
$('frame-seek').addEventListener('blur', endSceneScrub);
$('frame-seek').addEventListener('lostpointercapture', endSceneScrub);
window.addEventListener('pointerup', endSceneScrub);
window.addEventListener('pointercancel', endSceneScrub);
window.addEventListener('blur', endSceneScrub);
$('frame-select').addEventListener('change', () => {
  chooseSceneFrame($('frame-select').value);
});
for (const [id, delta] of [
    ['previous-frame', -1],
    ['next-frame', 1]
  ]) $(id).addEventListener('click', () => {
  const chooser = $('frame-select');
  chooser.selectedIndex += delta;
  chooser.dispatchEvent(new Event('change'));
});
$('latest-frame').addEventListener('click', () => {
  chooseSceneFrame(viewState.frame, !viewState.latest);
});

function matches(event) {
  if (state.role && event.role !== state.role) return false;
  if (!state.search) return true;
  return (JSON.stringify(event) + JSON.stringify(getView(event))).toLowerCase().includes(state.search.toLowerCase());
}

function drawPanels({
  llm = true
} = {}) {
  for (const key of panelCategories) {
    if (key === 'llm') {
      if (llm) drawDialogues();
      else $('llm-count').title = `${state.counts.llm || 0} source events loaded`;
      continue;
    }
    const box = $(key + '-events'),
      scroll = box.scrollTop;
    const rows = state.events[key].filter(matches);
    $(key + '-count').textContent = key === 'policy' ? `${rows.length} interactions` : (state.search || state.role ? `${rows.length} / ` : '') + (state.counts[key] || 0).toLocaleString();
    box.replaceChildren();
    if (!rows.length) {
      const finished = state.runs.find(r => r.key === state.key)?.result?.execution?.status === 'completed';
      const empty = node('div', 'empty');
      empty.append(node('strong', '', state.search || state.role ? 'No matching events' : finished && key === 'policy' ? 'No separate policy calls recorded' : 'Awaiting ' + categories[key].name + ' logs'));
      empty.append(node('span', '', state.search || state.role ? 'Adjust the search or role filter to see saved interactions.' : finished && key === 'policy' ?
        ($('framework') ? 'Model-generated actions appear in LLM and Execution above. This panel shows separately recorded policy calls.' :
          'Model-generated actions appear in LLM. This panel shows separately recorded policy calls.') : state.key ? 'Events will appear as they are recorded.' : 'Select an experiment to inspect its activity.'));
      box.append(empty);
    }
    for (const event of rows) {
      const b = node('button', 'event' + (state.selected?.event_id === event.event_id ? ' selected' : ''));
      const top = node('div', 'event-top'),
        bottom = node('div', 'event-bottom');
      const view = getView(event);
      top.append(node('time', '', time(event.timestamp)), node('span', 'event-name', view.title));
      const type = node('span', 'event-type' + (view.status === 'Failed' ? ' failed' : ''), view.status);
      top.append(type);
      if (view.role) bottom.append(node('span', 'role-tag', view.role));
      const d = event.data || {};
      const brief = [view.model, view.step !== null && view.step !== undefined ? `Step ${view.step}` : '', view.summary].filter(Boolean).join(' · ');
      bottom.append(node('span', 'event-preview', brief));
      if (view.images?.length) bottom.append(node('span', 'image-badge', `${view.images.length} images`));
      if (typeof d.duration_ms === 'number') bottom.append(node('span', '', (d.duration_ms / 1000).toFixed(2) + 's'));
      b.append(top, bottom);
      b.title = [view.title, view.summary].filter(Boolean).join(' · ');
      b.addEventListener('click', () => showEvent(event));
      box.append(b);
    }
    box.scrollTop = $('follow').checked ? box.scrollHeight : scroll;
  }
}
const protocolKeys = new Set(['id', 'event_id', 'run_id', 'episode_id', 'operation_id', 'parent_operation_id', 'session_id', 'request_id', 'thread_id', 'turn_id', 'client_id', 'service_id']);

function renderValue(value, label, run, depth = 0, raw = false) {
  if (!raw && value?.type === 'image' && value.data?.artifact_ref) return imageTile({
    reference: value.data,
    label: 'Images received by the model',
    encoding: value.data.encoding === 'base64' ? 'raster' : 'base64'
  }, run);
  if (!raw && value && typeof value === 'object' && value.artifact_ref) return renderArtifact(value, label, run);
  if (value !== null && typeof value === 'object') {
    const details = node('details', 'tree');
    details.open = depth < 2;
    details.append(node('summary', '', `${label}  ${Array.isArray(value) ? '[' + value.length + ']' : '{' + Object.keys(value).length + '}'}`));
    const children = node('div');
    let built = false;
    const build = () => {
      if (built) return;
      built = true;
      const metadata = {};
      for (const [key, item] of Object.entries(value)) {
        if (!raw && protocolKeys.has(key)) metadata[key] = item;
        else children.append(renderValue(item, key, run, depth + 1, raw));
      }
      if (Object.keys(metadata).length) children.append(renderValue(metadata, 'Developer fields · Call identifiers', run, 3, true));
    };
    details.addEventListener('toggle', () => {
      if (details.open) build();
    });
    if (details.open) build();
    details.append(children);
    return details;
  }
  const line = node('div', 'field');
  line.append(node('span', 'field-label', label + ':'), node('span', 'field-value', value === null ? 'null' : String(value)));
  return line;
}

function renderArtifact(ref, label, run) {
  const box = node('div', 'attachment'),
    url = fileURL(run, ref.artifact_ref);
  box.append(node('div', 'attachment-label', `${label}${ref.shape ? ' · ' + ref.shape.join(' × ') : ''}`));
  const link = node('a', '', 'Download attachment');
  link.href = url;
  link.target = '_blank';
  link.rel = 'noopener';
  const isImage = /\.(png|jpg|jpeg|webp)$/i.test(ref.artifact_ref) || /^data:image\/(png|jpeg|webp);/.test(ref.header || '');
  if (isImage) {
    box.append(imageTile({
      reference: ref,
      label,
      encoding: 'raster'
    }, run));
  } else if (ref.encoding === 'json' || ref.encoding === 'text' || /\.(txt|json)$/.test(ref.artifact_ref)) {
    const button = node('button', 'secondary', 'Show full content');
    button.addEventListener('click', async () => {
      button.disabled = true;
      button.textContent = 'Loading…';
      try {
        const response = await fetch(url, {
          signal: AbortSignal.timeout(15000)
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        if (Number(response.headers.get('Content-Length')) > 4 * 1024 * 1024) throw new Error('Attachment exceeds 4 MiB. Download to inspect.');
        const bytes = await response.arrayBuffer();
        if (ref.sha256 && window.crypto?.subtle) {
          const digest = await crypto.subtle.digest('SHA-256', bytes);
          const hex = [...new Uint8Array(digest)].map(x => x.toString(16).padStart(2, '0')).join('');
          if (hex !== ref.sha256) throw new Error('Attachment checksum mismatch');
        }
        const text = new TextDecoder().decode(bytes);
        box.append(renderValue(ref.encoding === 'json' || ref.artifact_ref.endsWith('.json') ? JSON.parse(text) : text, 'Content', run));
        button.remove();
      } catch (error) {
        button.textContent = error.message;
        button.disabled = false;
      }
    });
    box.append(button);
    if ((label === 'Input' || label === 'Output') && ref.encoding === 'json') queueMicrotask(() => button.click());
  }
  box.append(link);
  return box;
}

function showEvent(event, refresh = false) {
  const oldScroll = $('detail-dialog').scrollTop,
    developerOpen = $('developer-details').open;
  if (event.interaction) {
    showDialogue(event);
    return;
  }
  state.selected = event;
  const view = getView(event),
    run = state.key;
  $('detail-category').textContent = categories[event.category]?.name || event.category;
  $('detail-title').textContent = view.title;
  const meta = $('detail-meta');
  meta.replaceChildren();
  for (const [label, value] of [
      ['Time', date(event.timestamp)],
      ['Role', view.role || 'Unspecified'],
      ['Status', view.status],
      ['Model', view.model],
      ['Control step', view.step]
    ]) {
    if (value !== undefined && value !== null) meta.append(node('dt', '', label), node('dd', '', String(value)));
  }
  const body = $('detail-body');
  body.replaceChildren();
  if (view.summary) body.append(node('p', 'event-explanation', view.summary));
  if (event.category !== 'policy' && view.images?.length) {
    const gallery = node('div', 'image-gallery detail-gallery');
    for (const image of view.images) gallery.append(imageTile(image, run));
    body.append(gallery);
  }
  if (view.content !== null && view.content !== undefined) body.append(event.category === 'policy' ? renderPolicyContent(view.content, run, {
    label: 'Interaction content'
  }) : renderValue(view.content, 'Interaction content', run));
  const data = event.data || {};
  if (event.category === 'policy') {
    const operation = data.operation || '';
    body.append(Object.hasOwn(data, 'input_ref') ? renderPolicyContent(data.input_ref, run, {
      label: 'Policy input',
      operation
    }) : node('p', 'muted', 'No policy input saved in the current history window.'));
    body.append(Object.hasOwn(data, 'output_ref') ? renderPolicyContent(data.output_ref, run, {
      label: 'Policy output',
      operation,
      actions: ['predict_actions', 'predict_action', 'get_action'].includes(operation)
    }) : node('p', 'muted', event.event === 'call.started' ? 'Policy is running. Output will appear when it returns.' : event.event === 'call.failed' ? 'Call failed without policy output.' : 'No policy output saved in the current history window.'));
    if (event.event === 'call.failed') body.append(renderPolicyContent({
      error_type: data.error_type,
      error: data.error
    }, run, {
      label: 'Call failed',
      operation
    }));
  } else {
    if (Object.hasOwn(data, 'input_ref')) body.append(renderValue(data.input_ref, 'Input', run));
    if (Object.hasOwn(data, 'output_ref')) body.append(renderValue(data.output_ref, 'Output', run));
  }
  if (!Object.hasOwn(data, 'input_ref') && !Object.hasOwn(data, 'output_ref') && view.content == null && event.event !== 'call.failed') {
    const technical = new Set(['session_id', 'service_id', 'request_id', 'operation_id', 'parent_operation_id', 'model', 'adapter', 'settings', 'options', 'visibility', 'method', 'kind', 'payload', 'source']);
    const publicData = Object.fromEntries(Object.entries(data).filter(([key]) => !technical.has(key)));
    if (Object.keys(publicData).length) body.append(event.category === 'policy' ? renderPolicyContent(publicData, run, {
      label: 'Record contents'
    }) : renderValue(publicData, 'Record contents', run));
  }
  $('developer-details').open = false;
  $('developer-body').replaceChildren(renderValue(event.policyCall?.sources || event, 'Full source event', run, 3, true));
  $('related').disabled = !event.operation_id;
  $('copy-event').textContent = 'Copy raw JSON';
  if (!refresh) $('detail-dialog').showModal();
  else {
    $('detail-dialog').scrollTop = oldScroll;
    $('developer-details').open = developerOpen;
  }
  drawPanels();
}
$('related').addEventListener('click', () => {
  state.search = state.selected.operation_id;
  state.role = '';
  $('role').value = '';
  $('event-search').value = state.search;
  $('detail-dialog').close();
  updateFilters();
  drawPanels();
});
$('copy-event').addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(JSON.stringify(state.selected.interaction?.sources || state.selected.policyCall?.sources || state.selected, null, 2));
    $('copy-event').textContent = 'Copied';
  } catch {
    $('copy-event').textContent = 'Copy failed. Select and copy the text.';
  }
});
$('run-search').addEventListener('input', drawRuns);
$('event-search').addEventListener('input', () => {
  state.search = $('event-search').value;
  drawPanels();
});
$('role').addEventListener('change', () => {
  state.role = $('role').value;
  updateFilters();
  drawPanels();
});
$('episode').addEventListener('change', () => {
  state.episode = $('episode').value;
  resetStream();
});

function updateFilters() {
  const count = Number(Boolean(state.episode)) + Number(Boolean(state.role));
  $('filter-count').textContent = count;
  $('filter-count').hidden = !count;
  $('activity-filters').classList.toggle('has-filters', count > 0);
  $('clear-filters').disabled = !count;
}
$('clear-filters').addEventListener('click', () => {
  if (state.episode) {
    $('episode').value = '';
    $('episode').dispatchEvent(new Event('change'));
  } else {
    state.role = '';
    $('role').value = '';
    updateFilters();
    drawPanels();
  }
});
$('activity-filters').addEventListener('keydown', event => {
  if (event.key === 'Escape') {
    $('activity-filters').open = false;
    $('activity-filters').querySelector('summary').focus();
  }
});
document.addEventListener('click', event => {
  if (!$('activity-filters').contains(event.target)) $('activity-filters').open = false;
});

function sizeActivity() {
  const panels = $('panels');
  const top = panels.getBoundingClientRect().top + window.scrollY;
  const height = Math.max(300, Math.floor(window.innerHeight - top - 64)) + 'px';
  if (panels.style.getPropertyValue('--activity-height') !== height) panels.style.setProperty('--activity-height', height);
}
const layoutObserver = new ResizeObserver(() => requestAnimationFrame(sizeActivity));
for (const target of document.querySelectorAll('.run-header, #scene, #notice, #connection-error, #recording-status, #experiment-launch, #cells, #method-state, .activity-heading')) layoutObserver.observe(target);
window.addEventListener('resize', sizeActivity);
sizeActivity();
$('follow').addEventListener('change', drawPanels);
$('reload').addEventListener('click', resetStream);
$('pause').addEventListener('click', () => {
  state.paused = !state.paused;
  $('pause').textContent = state.paused ? 'Resume updates' : 'Pause updates';
  connection(true);
  if (!state.paused) {
    clearTimeout(state.timer);
    state.timer = setTimeout(poll, 0);
  }
});
for (const button of document.querySelectorAll('.close-dialog')) button.addEventListener('click', () => button.closest('dialog').close());
for (const dialog of document.querySelectorAll('dialog')) dialog.addEventListener('click', event => {
  if (event.target === dialog) {
    const r = dialog.getBoundingClientRect();
    if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) dialog.close();
  }
});
$('media-dialog').addEventListener('close', () => {
  for (const video of $('media-body').querySelectorAll('video')) video.pause();
});
$('media-button').addEventListener('click', () => showMedia());
async function showMedia(cell = null) {
  const run = state.key;
  $('media-body').replaceChildren(node('p', 'muted', 'Loading recordings…'));
  $('media-dialog').showModal();
  try {
    const data = await api('/api/media', {
      run
    });
    $('media-body').replaceChildren();
    const files = cell ? data.files.filter(file => file.episode === cell.episode) : data.files;
    if (!files.length) $('media-body').append(node('p', 'muted', 'No recordings saved for this trajectory yet. Check again after recording finishes.'));
    for (const file of files) {
      const card = node('div', 'media-card'),
        video = node('video');
      video.controls = true;
      video.preload = 'metadata';
      video.src = fileURL(run, file.path);
      card.append(node('p', '', file.cameras?.length ? `${file.episode} · ${file.cameras.map(camera => cameraNames[camera] || camera).join(' / ')} · Synchronized playback` : file.path));
      let clip = null;
      if (cell && file.frame_map) {
        try {
          const response = await fetch(fileURL(run, file.frame_map));
          if (response.ok) clip = cellMediaWindow(await response.json(), cell.before, cell.after);
        } catch {
          /* Keep full video accessible when mapping is unavailable. */
        }
      }
      if (cell) card.append(node('p', 'muted', clip ? `Cell ${cell.number} · Native steps ${cell.before} → ${cell.after} · Aligned to recorded frames; playback time excludes model latency` : 'Frame mapping unavailable. Showing the full recording.'));
      const controls = node('div', 'cell-actions'),
        rate = node('select');
      rate.setAttribute('aria-label', 'Playback speed');
      for (const value of [0.25, 0.5, 1]) rate.add(new Option(`${value}×`, String(value)));
      rate.value = cell ? '0.25' : '1';
      video.defaultPlaybackRate = Number(rate.value);
      video.playbackRate = Number(rate.value);
      rate.addEventListener('change', () => video.playbackRate = Number(rate.value));
      controls.append(rate);
      if (clip) {
        video.addEventListener('loadedmetadata', () => {
          video.currentTime = clip.start;
          video.playbackRate = Number(rate.value);
        }, {
          once: true
        });
        video.addEventListener('timeupdate', () => {
          if (!video.paused && video.currentTime >= clip.end) {
            video.pause();
            video.currentTime = clip.end - 0.001;
          }
        });
        const play = node('button', 'secondary', 'Play cell clip');
        play.addEventListener('click', () => {
          video.currentTime = clip.start;
          video.play().catch(() => {});
        });
        controls.append(play);
      }
      card.append(controls, video);
      $('media-body').append(card);
    }
  } catch (error) {
    $('media-body').replaceChildren(node('p', 'muted', error.message));
  }
}

function drawCells() {
  const cells = collectCellExecutions(state.events.runtime, state.events.benchmark, llmState.items, getView);
  $('cells').hidden = !cells.length;
  if (!cells.length) return;
  if (!cells.some(c => c.id === cellState.selected)) cellState.selected = cells[0].id;
  const cell = cells.find(c => c.id === cellState.selected);
  const signature = JSON.stringify([state.key, cells]);
  if (signature === cellState.signature && $('cell-tabs').dataset.selected === cell.id) return;
  cellState.signature = signature;
  $('cell-count').textContent = `${cells.length} executed cells`;
  $('cell-tabs').dataset.selected = cell.id;
  $('cell-tabs').replaceChildren();
  const episodes = [...new Set(cells.map(c => c.episode))];
  for (const entry of cells) {
    const title = (episodes.length > 1 ? `Trajectory ${episodes.indexOf(entry.episode)+1} · ` : '') + `Cell ${entry.number} · ${entry.status}`;
    const button = node('button', 'secondary', title);
    button.setAttribute('aria-pressed', String(entry.id === cell.id));
    button.addEventListener('click', () => {
      cellState.selected = entry.id;
      drawCells();
    });
    $('cell-tabs').append(button);
  }
  $('cell-code').textContent = cell.code;
  const asText = value => typeof value === 'string' ? value : JSON.stringify(value, null, 2);
  $('cell-output').textContent = [cell.stdout, cell.stderr, cell.value != null ? 'Final expression: ' + asText(cell.value) : null, cell.error ? asText(cell.error) : null].filter(v => v !== null && v !== undefined && v !== '').join('\n') || '(No explicit text output)';
  $('cell-status').textContent = cell.status;
  $('cell-status').className = cell.status === 'Code error' ? 'negative' : '';
  const metrics = [cell.interaction ? `Related model interaction · ${dialogueTitle(cell.interaction)}` : 'No matching model interaction in this window',
    cell.controls == null ? 'Control step range not recorded' : `${cell.controls} control ${cell.controls === 1 ? 'step' : 'steps'} executed`,
    cell.before != null ? `Native steps ${cell.before} → ${cell.after}` : null,
    cell.llm_inside != null ? `${cell.llm_inside} planning requests inside this cell` : null
  ];
  $('cell-meta').replaceChildren(...metrics.filter(Boolean).map(m => node('span', '', m)));
  $('cell-actions').replaceChildren();
  for (const [label, step] of [
      ['Before execution', cell.before],
      ['After execution', cell.after]
    ]) {
    const key = cell.episode + ':' + step,
      button = node('button', 'secondary', label);
    button.disabled = step == null || !viewState.observations.has(key);
    button.addEventListener('click', () => {
      chooseSceneFrame(key);
      $('scene').scrollIntoView({
        behavior: 'smooth',
        block: 'start'
      });
    });
    $('cell-actions').append(button);
  }
  if (cell.interaction) {
    const button = node('button', 'secondary', 'View model interaction');
    button.addEventListener('click', () => showDialogue(cell.interaction));
    $('cell-actions').append(button);
  }
  const movie = node('button', 'secondary', 'Replay cell recording');
  movie.addEventListener('click', () => showMedia(cell));
  $('cell-actions').append(movie);
  const evidence = node('button', 'secondary', 'View execution record');
  evidence.addEventListener('click', () => showEvent(cell.event));
  $('cell-actions').append(evidence);
  $('cell-call-body').replaceChildren();
  if (!Array.isArray(cell.calls)) $('cell-call-body').append(node('p', 'muted', 'This older record has no primitive trace. Source code does not establish executed call counts.'));
  else {
    if (!cell.calls.length) $('cell-call-body').append(node('p', 'muted', 'No robot API calls in this cell.'));
    const list = node('ol', 'cell-call-list');
    for (const call of cell.calls) {
      const item = node('li');
      item.append(node('strong', '', call.name || call.tool || 'Call'));
      item.append(node('pre', '', JSON.stringify(call.args ?? call.kwargs ?? {}, null, 2)));
      if (call.t != null) item.append(node('span', 'muted', `${call.t}s after cell start · `));
      if (call.s != null || call.elapsed_s != null) item.append(node('span', 'muted', `Duration ${call.s ?? call.elapsed_s}s`));
      if (call.ok != null) item.append(node('span', 'muted', call.ok ? ' · Returned' : ' · Call failed'));
      if (call.error) item.append(node('pre', '', asText(call.error)));
      if (call.summary) item.append(node('pre', '', asText(call.summary)));
      list.append(item);
    }
    $('cell-call-body').append(list);
  }
  $('cell-calls').open = cell.image_kind === 'requested';
  const imageLabel = cell.image_kind === 'requested' ? 'Images requested by this cell (see the model interaction for its context)' : 'Images returned to the model by this cell';
  const imageCount = cell.image_count ?? cell.images.length;
  $('cell-image-note').textContent = cell.images_known ? `${imageLabel}: ${imageCount} images${imageCount!==cell.images.length ? ` (${cell.images.length} previewed below; all references remain in the source record)`:''}` : 'This older record does not associate look images with cells. Inspect the next model input; a missing association does not mean zero images.';
  $('cell-images').replaceChildren(...cell.images.map((img, index) => imageTile({
    ...img,
    label: `${cell.image_kind==='requested'?'Requested':'Feedback'} image ${index+1}`
  }, state.key)));
  $('cell-note').textContent = [cell.link, cell.restarted ? 'Python worker restarted; session state may have been lost.' : null,
    'Control steps come from execution records, independently of primitive call counts. Camera frames and model images are shown separately.'
  ].filter(Boolean).join(' · ');
}

drawPanels();
refreshRuns();
setInterval(refreshRuns, 5000);
