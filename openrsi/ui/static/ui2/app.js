import {
  METHODS,
  RunStore,
  methodOf,
  taskTitle,
  benchmarkName,
  executionLabel,
  outcomeLabel,
  formatDate,
  duration,
  api,
  fileURL,
  imageURL,
  collectAttachments,
  plainText,
  renderContent,
  el,
} from '/ui-shared/data.js';

const $ = id => document.getElementById(id);
const store = new RunStore();
const state = {
  method: '',
  runSearch: '',
  search: '',
  actor: '',
  tab: 'activity',
  selected: null,
  detailTab: '',
  frame: null,
  follow: true,
  position: 1,
  runSignature: '',
  frameRelation: '',
  cameraSignature: '',
  activitySignature: '',
  inspectorSignature: '',
  timelineSignature: '',
};
const cameraNames = {
  overview: 'Head camera',
  cam_head: 'Head camera',
  head: 'Head camera',
  left_hand: 'Left wrist camera',
  cam_left_wrist: 'Left wrist camera',
  right_hand: 'Right wrist camera',
  cam_right_wrist: 'Right wrist camera',
  montage: 'Camera montage',
};
const actorNames = {
  operator: 'Planning',
  planner: 'Planning',
  screen: 'Screening',
  judge: 'Judgment',
  expert: 'Expert',
  vla: 'VLA',
  policy: 'Policy',
  environment: 'Environment',
  executor: 'Execution',
  primitives: 'Primitives',
};
const typeNames = {
  model: 'Model',
  cell: 'Python',
  policy: 'Policy',
  robot: 'Robot',
  runtime: 'Runtime'
};
const clock = value => {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleTimeString('en-US', {
    hour12: false
  });
};
const elapsed = ms => {
  const seconds = Math.max(0, Math.round(ms / 1000));
  const minutes = Math.floor(seconds / 60);
  return `${String(minutes).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`;
};
const actor = item => item.role || item.view?.role || item.type;
const actorName = item => actorNames[actor(item)] || typeNames[actor(item)] || actor(item) || 'Unspecified';
const selectedItem = () => store.activity.find(item => item.id === state.selected);
const shortDate = value => {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? 'Date unavailable' : date.toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric'
  });
};
const relevantResult = () => store.result || {};
const runMethod = run => methodOf(run.manifest || {});

function empty(title, message, extraClass = '') {
  const node = el('div', 'empty ' + extraClass);
  node.append(el('strong', '', title));
  if (message) node.append(el('span', '', message));
  return node;
}

function updateURL() {
  const params = new URLSearchParams();
  if (store.key) params.set('run', store.key);
  if (store.episode) params.set('episode', store.episode);
  if (state.method) params.set('method', state.method);
  history.replaceState(null, '', '/ui2/' + (params.size ? '?' + params : ''));
  for (const link of document.querySelectorAll('a[href^="/ui3/"]')) {
    const hash = link.getAttribute('href').includes('#compare') ? '#compare' : '';
    link.href = '/ui3/' + (store.key ? '?' + new URLSearchParams({
      run: store.key
    }) : '') + hash;
  }
}

function drawMethods() {
  const filters = $('method-filters');
  const methods = [...METHODS];
  for (const run of store.runs) {
    const method = runMethod(run);
    if (method.id && !methods.some(item => item.id === method.id)) methods.push(method);
  }
  filters.replaceChildren();
  for (const method of methods) {
    const count = store.runs.filter(run => runMethod(run).id === method.id).length;
    const button = el('button', 'method-filter' + (state.method === method.id ? ' active' : ''));
    button.append(el('span', '', method.label));
    if (count) button.append(el('span', 'method-count', count));
    button.setAttribute('aria-pressed', String(state.method === method.id));
    button.title = `${method.label} · ${count} recorded ${count === 1 ? 'experiment' : 'experiments'}`;
    button.addEventListener('click', () => {
      state.method = state.method === method.id ? '' : method.id;
      state.runSignature = '';
      drawMethods();
      drawRuns();
      updateURL();
    });
    filters.append(button);
  }
  $('clear-method').hidden = !state.method;
}

function drawRuns() {
  const runs = store.runs.filter(run => (!state.method || runMethod(run).id === state.method) && [run.key, run.manifest.name, taskTitle(run.manifest), runMethod(run).label].join(' ').toLowerCase().includes(state.runSearch));
  $('run-count').textContent = `${runs.length}${runs.length !== store.runs.length ? ' / ' + store.runs.length : ''}`;
  const signature = JSON.stringify([store.key, state.method, state.runSearch,
    runs.map(run => [run.key, run.result?.execution?.status, run.result?.task?.success])
  ]);
  if (signature === state.runSignature) return;
  state.runSignature = signature;
  const scroll = $('runs').scrollTop;
  $('runs').replaceChildren();
  if (!runs.length) {
    $('runs').append(el('p', 'sidebar-empty', state.method || state.runSearch ?
      'No recorded experiments match these filters. Clear a filter to see more.' :
      'No experiments yet. Saved recordings will appear here.'));
  }
  for (const run of runs) {
    const button = el('button', 'run-item' + (run.key === store.key ? ' active' : ''));
    button.dataset.key = run.key;
    const title = taskTitle(run.manifest),
      experiment = run.manifest.experiment || {};
    button.append(el('strong', '', title));
    const meta = el('small');
    meta.append(el('i', 'run-state-dot ' + (run.result?.execution?.status || '')));
    const bits = [shortDate(run.manifest.created_at),
      experiment.seed != null ? `Seed ${experiment.seed}` : '',
      experiment.layout != null ? `Layout ${experiment.layout}` : ''
    ];
    meta.append(document.createTextNode(bits.filter(Boolean).join(' · ')));
    button.append(meta);
    button.title = `${run.manifest.name || run.key} · ${runMethod(run).label} · ${executionLabel(run.result?.execution?.status)}`;
    if (run.key === store.key) button.setAttribute('aria-current', 'true');
    button.addEventListener('click', () => selectRun(run.key));
    $('runs').append(button);
  }
  $('runs').scrollTop = scroll;
}

async function selectRun(key, episode = '') {
  state.selected = null;
  state.detailTab = '';
  state.frame = null;
  state.frameRelation = '';
  state.follow = true;
  state.position = 1;
  state.actor = '';
  state.search = '';
  $('activity-search').value = '';
  $('inspector').classList.remove('open');
  resetSignatures();
  const promise = store.select(key, episode);
  updateURL();
  await promise;
}

function resetSignatures() {
  state.runSignature = state.cameraSignature = state.activitySignature = '';
  state.inspectorSignature = state.timelineSignature = '';
}

function drawHeader() {
  const manifest = store.manifest || {},
    experiment = manifest.experiment || {};
  $('task-title').textContent = store.key ? taskTitle(manifest) : 'Your experiments, in focus.';
  const benchmark = benchmarkName(manifest);
  $('benchmark').textContent = benchmark;
  $('benchmark').hidden = !benchmark;
  const meta = $('run-meta');
  meta.replaceChildren();
  if (store.key) {
    meta.append(el('span', 'method-badge', methodOf(manifest).label));
    const bits = [experiment.seed != null ? `Seed ${experiment.seed}` : '',
      experiment.layout != null ? `Layout ${experiment.layout}` : '',
      formatDate(manifest.created_at)
    ];
    meta.append(el('span', '', bits.filter(Boolean).join(' · ')));
  } else meta.append(el('span', '', 'Select an experiment to inspect its recorded activity.'));
  $('run-id').textContent = manifest.name || store.key || '';
  $('run-id').title = store.key || '';
  const result = relevantResult(),
    execution = result.execution?.status;
  $('execution-status').textContent = store.loading ? 'Loading' : store.key ? executionLabel(execution) : '—';
  $('execution-status').className = execution === 'error' ? 'negative' : execution === 'running' ? 'positive' : '';
  const success = result.task?.success;
  $('task-outcome').textContent = outcomeLabel(success, !store.episode && (manifest.episodes?.length || 0) > 1);
  $('task-outcome').className = success === true ? 'positive' : success === false ? 'negative' : '';
  $('recordings').disabled = !store.key;
  const connection = $('connection');
  connection.className = 'connection' + (!store.connected ? ' disconnected' : store.paused ? ' paused' : '');
  connection.querySelector('span').textContent = !store.connected ? (store.error ? 'Disconnected · Retrying' : 'Connecting') : store.paused ? 'Updates paused' : 'Logs connected';
  $('pause-updates').textContent = store.paused ? '▷' : 'Ⅱ';
  $('pause-updates').title = store.paused ? 'Resume updates' : 'Pause updates';
  $('pause-updates').setAttribute('aria-label', $('pause-updates').title);
  $('timeline-note').textContent = store.paused ? 'Paused' : state.follow ? 'Live updates' : 'Recorded view';
  const issues = [...(store.listErrors || []), ...(store.errors || [])].map(issue => typeof issue === 'string' ? issue : [issue.run, issue.stream, issue.error].filter(Boolean).join(' · '));
  if (store.error) issues.unshift(store.error);
  const recording = manifest.recording || {};
  if (recording.finalization_error) issues.push('Dataset export: ' + recording.finalization_error);
  if (recording.media_export?.status === 'error') issues.push('Media export: ' + (recording.media_export.reason || 'Error recorded'));
  const unique = [...new Set(issues.filter(Boolean))];
  $('notice').hidden = !unique.length;
  $('notice-title').textContent = `${unique.length} recording ${unique.length === 1 ? 'notice' : 'notices'}`;
  $('notice-content').replaceChildren(...unique.map(issue => el('p', '', issue)));
}

function cameraTile(image, label = null) {
  const figure = el('figure', 'camera-tile'),
    button = el('button', 'camera-button'),
    img = el('img');
  const title = label || cameraNames[image.label] || image.label || 'Recorded observation';
  img.src = imageURL(image, store.key);
  img.alt = title;
  img.loading = 'lazy';
  button.setAttribute('aria-label', 'Inspect ' + title);
  img.addEventListener('error', () => {
    img.hidden = true;
    button.append(el('span', 'image-unavailable', 'Image unavailable'));
  }, {
    once: true
  });
  button.append(img);
  button.addEventListener('click', () => {
    $('image-title').textContent = title;
    $('full-image').alt = title;
    $('full-image').hidden = false;
    $('image-error').hidden = true;
    $('full-image').src = img.src;
    $('image-dialog').showModal();
  });
  figure.append(button, el('figcaption', '', title));
  return figure;
}

function currentFrame() {
  if (!store.frames.length) return null;
  return state.follow ? store.frames.at(-1) : store.frames.find(frame => frame.id === state.frame) || store.frames.at(-1);
}

function drawCameras() {
  const frame = currentFrame();
  const optionsSignature = store.frames.map(item => item.id).join('|');
  if ($('frame-select').dataset.signature !== optionsSignature) {
    const episodes = [...new Set(store.frames.map(item => item.episode))];
    $('frame-select').replaceChildren(...store.frames.map(item => new Option(
      (episodes.length > 1 ? `T${episodes.indexOf(item.episode) + 1} · ` : '') + `Step ${item.step ?? '—'}`, item.id)));
    if (!store.frames.length) $('frame-select').append(new Option('No observations', ''));
    $('frame-select').dataset.signature = optionsSignature;
  }
  $('frame-select').disabled = !frame;
  const index = store.frames.findIndex(item => item.id === frame?.id);
  $('previous-frame').disabled = index <= 0;
  $('next-frame').disabled = index < 0 || index >= store.frames.length - 1;
  $('follow-frame').classList.toggle('is-active', state.follow);
  $('follow-frame').setAttribute('aria-pressed', String(state.follow));
  const frameWindow = store.framesTruncated ? ' · Latest 500 observations' : '';
  $('observation-note').textContent = frame ? `${state.frameRelation || (store.more ? 'Loading history · Latest loaded observation' : state.follow ? 'Latest observation' : 'Recorded observation')} · ${clock(frame.event.timestamp)}${frameWindow}` :
    'Recorded camera views appear when available';
  $('frame-select').value = frame?.id || '';
  const signature = [store.key, frame?.id, frame?.event.event_id].join(':');
  if (signature === state.cameraSignature) return;
  state.cameraSignature = signature;
  $('cameras').replaceChildren();
  if (!frame) $('cameras').append(empty(store.loading ? 'Loading observations' : 'No camera observations recorded',
    'This view shows recorded observations independently of model input images.', 'camera-empty'));
  else $('cameras').append(...frame.images.map(image => cameraTile(image)));
}

function timelineData() {
  const items = store.activity;
  const dates = items.map(item => new Date(item.timestamp).getTime());
  const timed = dates.length > 0 && dates.every(Number.isFinite);
  const values = timed ? dates : items.map(item => item.sequence);
  const start = values.length ? Math.min(...values) : 0;
  const end = values.length ? Math.max(...items.map((item, index) => values[index] +
    (timed ? Math.max(0, item.view?.duration_ms ?? item.raw?.data?.duration_ms ?? 0) : 0))) : 0;
  const span = Math.max(1, end - start);
  return {
    items,
    timed,
    start,
    end,
    span,
    value: item => timed ? new Date(item.timestamp).getTime() : item.sequence
  };
}

function drawTimeline() {
  const data = timelineData(),
    frame = currentFrame();
  const selected = selectedItem();
  if (state.follow) state.position = 1;
  else if (frame && !selected) state.position = Math.max(0, Math.min(1, ((data.timed ? new Date(frame.event.timestamp).getTime() : frame.event.sequence) - data.start) / data.span));
  $('timeline-scrubber').disabled = !data.items.length;
  $('timeline-scrubber').value = String(Math.round(state.position * 1000));
  $('timeline-time').textContent = !data.items.length ? 'No timeline yet' : data.timed ?
    `${elapsed(data.span * state.position)} / ${elapsed(data.span)}` : `${Math.round(data.start + data.span * state.position)} / ${data.end}`;
  const signature = [store.key, data.items.length, data.items.at(-1)?.id, data.items.at(-1)?.status,
    data.span, state.selected
  ].join('|');
  if (signature !== state.timelineSignature) {
    state.timelineSignature = signature;
    $('timeline').replaceChildren();
    if (!data.items.length) {
      $('timeline').append(el('p', 'empty compact', store.loading ? 'Loading recorded event lanes…' : 'Event lanes appear when activity is recorded.'));
      return;
    }
    const axis = el('div', 'timeline-axis'),
      ticks = el('div', 'axis-ticks');
    axis.append(el('span', '', data.timed ? 'Elapsed time' : 'Sequence'));
    for (let i = 0; i <= 4; i++) ticks.append(el('span', '', data.timed ? elapsed(data.span * i / 4) : Math.round(data.start + data.span * i / 4)));
    axis.append(ticks);
    const lanes = el('div', 'timeline-lanes'),
      names = [...new Set(data.items.map(actor))];
    const priorities = {
      model: 0,
      cell: 1,
      policy: 2,
      robot: 3,
      runtime: 4
    };
    const lanePriority = name => Math.min(...data.items.filter(item => actor(item) === name).map(item => priorities[item.type]));
    names.sort((a, b) => lanePriority(a) - lanePriority(b));
    for (const name of names) {
      const lane = el('div', 'timeline-lane'),
        track = el('div', 'lane-track');
      const example = data.items.find(item => actor(item) === name),
        label = el('span', 'lane-label', actorName(example));
      label.title = `Recorded actor: ${name || 'unspecified'}`;
      lane.append(label);
      for (const item of data.items.filter(row => actor(row) === name)) {
        const button = el('button', 'timeline-event ' + item.type + (state.selected === item.id ? ' selected' : ''));
        const left = Math.max(0, Math.min(99.5, (data.value(item) - data.start) / data.span * 100));
        const rawDuration = item.view?.duration_ms ?? item.raw?.data?.duration_ms;
        const width = data.timed && Number.isFinite(rawDuration) ? Math.max(.45, rawDuration / data.span * 100) : .5;
        button.style.left = left + '%';
        button.style.width = Math.min(100 - left, width) + '%';
        button.title = `${actorName(item)} · ${item.title} · ${clock(item.timestamp)}`;
        button.setAttribute('aria-label', button.title);
        button.addEventListener('click', () => selectEvent(item));
        track.append(button);
      }
      lane.append(track);
      lanes.append(lane);
    }
    const cursor = el('span', 'timeline-cursor');
    cursor.setAttribute('aria-hidden', 'true');
    cursor.id = 'timeline-cursor';
    lanes.append(cursor);
    $('timeline').append(axis, lanes);
  }
  const cursor = $('timeline-cursor');
  if (cursor) {
    const lane = $('timeline').querySelector('.timeline-lane');
    const offset = lane ? Number.parseFloat(getComputedStyle(lane).gridTemplateColumns) || 97 : 97;
    cursor.style.left = `calc(${state.position * 100}% + ${offset * (1 - state.position)}px)`;
  }
}

function frameForEvent(item) {
  const same = store.frames.filter(frame => frame.episode === item.episode);
  if (!same.length) return null;
  const step = item.cell?.after ?? item.step;
  if (step != null) {
    const exact = same.find(frame => frame.step === step);
    if (exact) return exact;
  }
  return same.filter(frame => frame.event.sequence <= item.sequence).at(-1) || null;
}

function selectEvent(item) {
  state.selected = item.id;
  state.detailTab = item.cell ? 'code' : item.interaction ? 'output' : 'record';
  const previous = currentFrame();
  state.follow = false;
  const frame = frameForEvent(item);
  state.frame = frame?.id || previous?.id || null;
  const exactStep = item.cell?.after ?? item.step;
  state.frameRelation = !frame ? 'No earlier loaded observation for this event · Camera unchanged' :
    exactStep != null && frame.step === exactStep ? 'Observation at selected execution step' : 'Nearest earlier loaded observation';
  const data = timelineData();
  state.position = Math.max(0, Math.min(1, (data.value(item) - data.start) / data.span));
  state.activitySignature = state.inspectorSignature = state.timelineSignature = '';
  $('inspector').classList.add('open');
  drawCameras();
  drawTimeline();
  drawActivity();
  drawInspector();
}

function activityItems() {
  return store.activity.filter(item => (!state.actor || actor(item) === state.actor) &&
    (state.tab !== 'execution' || ['cell', 'policy', 'robot'].includes(item.type)) &&
    (!state.search || [item.title, item.summary, actorName(item), item.status, item.step,
        item.cell?.code || '', item.interaction ? plainText(item.interaction.output).slice(0, 12000) : ''
      ]
      .join(' ').toLowerCase().includes(state.search)));
}

function drawFilters() {
  const ids = store.manifest?.episodes || [];
  const signature = ids.join('|');
  if ($('episode-filter').dataset.signature !== signature) {
    $('episode-filter').replaceChildren(new Option('All trajectories', ''), ...ids.map((id, index) => new Option(`Trajectory ${index + 1}`, id)));
    $('episode-filter').dataset.signature = signature;
  }
  $('episode-filter').value = store.episode;
  const actors = [...new Set(store.activity.map(actor))].filter(Boolean).sort();
  const actorSignature = actors.join('|');
  if ($('actor-filter').dataset.signature !== actorSignature) {
    $('actor-filter').replaceChildren(new Option('All actors', ''), ...actors.map(name => new Option(
      actorName(store.activity.find(item => actor(item) === name)), name)));
    $('actor-filter').dataset.signature = actorSignature;
  }
  $('actor-filter').value = state.actor;
  const count = Number(Boolean(store.episode)) + Number(Boolean(state.actor));
  $('filter-count').textContent = count;
  $('filter-count').hidden = !count;
  $('reset-filters').disabled = !count;
}

function rowFor(item) {
  const button = el('button', 'activity-row' + (state.selected === item.id ? ' selected' : ''));
  button.dataset.id = item.id;
  button.setAttribute('aria-pressed', String(state.selected === item.id));
  button.append(el('span', 'row-chevron', '›'));
  const badge = el('span', 'actor-badge ' + item.type, item.type === 'cell' ? 'Python' : actorName(item));
  badge.title = 'Recorded actor: ' + (actor(item) || 'unspecified');
  button.append(badge);
  const content = el('span', 'row-content');
  content.append(el('strong', 'row-title', item.title || 'Recorded event'));
  const summary = item.cell ? [item.cell.controls != null ? `${item.cell.controls} control steps` : 'Step range not recorded',
      item.cell.images_known ? `${item.cell.image_count ?? item.cell.images?.length ?? 0} ${item.cell.image_kind === 'requested' ? 'requested' : 'feedback'} images` : 'Legacy image association unavailable'
    ].join(' · ') :
    item.interaction ? [item.interaction.model, item.interaction.step != null ? `Step ${item.interaction.step}` : '', item.status].filter(Boolean).join(' · ') : [item.step != null ? `Step ${item.step}` : '', item.summary || item.status].filter(Boolean).join(' · ');
  content.append(el('span', 'row-summary', summary || 'Select for the recorded contents'));
  button.append(content, el('time', 'row-time', clock(item.timestamp)));
  const milliseconds = item.view?.duration_ms ?? item.raw?.data?.duration_ms;
  button.append(el('span', 'row-duration', Number.isFinite(milliseconds) ? duration(milliseconds) : ''));
  if (state.selected === item.id && item.cell) {
    const receipts = el('span', 'row-receipts');
    for (const text of [item.cell.controls != null ? `${item.cell.controls} control steps recorded${item.cell.before != null && item.cell.after != null ? ` · Native steps ${item.cell.before} → ${item.cell.after}` : ''}` : '',
        item.cell.images_known ? `${item.cell.image_count ?? item.cell.images?.length ?? 0} ${item.cell.image_kind === 'requested' ? 'images requested by the cell' : 'images returned as feedback'}` : ''
      ]) {
      if (!text) continue;
      const receipt = el('span', 'row-receipt');
      receipt.append(el('span', 'receipt-check', '✓'), document.createTextNode(text));
      receipts.append(receipt);
    }
    button.append(receipts);
  }
  button.title = [item.title, summary].filter(Boolean).join(' · ');
  button.addEventListener('click', () => selectEvent(item));
  return button;
}

function drawActivity() {
  const panel = $('activity-panel');
  for (const button of document.querySelectorAll('[data-tab]')) {
    const active = button.dataset.tab === state.tab;
    button.classList.toggle('active', active);
    button.setAttribute('aria-selected', String(active));
    button.tabIndex = active ? 0 : -1;
  }
  panel.setAttribute('aria-labelledby', 'tab-' + state.tab);
  $('activity-search').placeholder = state.tab === 'artifacts' ? 'Search artifact names…' : 'Search activity…';
  const items = activityItems();
  const signature = JSON.stringify([store.key, store.loading, store.activity.length,
    store.activity.at(-1)?.id, store.activity.at(-1)?.status, store.dialogues.at(-1)?.interaction,
    state.tab, state.search, state.actor, state.selected, store.media.length,
    store.methodState, store.truncated, store.eventTruncated, store.framesTruncated, store.more
  ]);
  $('activity-count').textContent = state.tab === 'context' ? 'Recorded context · Source linked' :
    state.tab === 'artifacts' ? 'Saved attachments & media' : `${items.length.toLocaleString()} ${state.tab === 'execution' ? 'execution records' : 'events'}${items.length > 600 ? ' · Latest 600 shown' : ''}`;
  $('sync-status').textContent = store.paused ? 'Updates paused' : store.more ? 'Loading history…' : store.connected ? 'Synced · ' + clock(Date.now()) : 'Awaiting connection';
  if (signature === state.activitySignature) return;
  state.activitySignature = signature;
  const scroll = panel.scrollTop;
  panel.replaceChildren();
  if (state.tab === 'context') drawContext(panel);
  else if (state.tab === 'artifacts') drawArtifacts(panel);
  else {
    if (store.truncated || store.eventTruncated) panel.append(el('p', 'window-note', 'Recent record window. Earlier events may not be loaded; full history remains on disk.'));
    if (!items.length) panel.append(empty(store.loading ? 'Loading recorded activity' : state.search || state.actor ? 'No matching events' :
      state.tab === 'execution' ? 'No execution records in this window' : 'No activity recorded yet',
      state.search || state.actor ? 'Try a different search or reset the actor filter.' : 'Only events saved in this experiment are shown.'));
    panel.append(...items.slice(-600).map(rowFor));
  }
  panel.scrollTop = scroll;
}

function currentInteraction() {
  const selected = selectedItem();
  if (selected?.interaction) return {
    raw: selected.raw,
    view: selected.interaction,
    relation: 'Selected model interaction'
  };
  if (selected?.cell?.interaction) return {
    raw: selected.cell.interaction,
    view: selected.cell.interaction.interaction,
    relation: 'Model interaction linked by tool call ID'
  };
  const latest = store.dialogues.at(-1);
  return latest ? {
    raw: latest,
    view: latest.interaction,
    relation: 'Latest recorded model interaction'
  } : null;
}

function rich(value, options = {}) {
  const wrapper = el('div', 'detail-rich');
  wrapper.append(renderContent(value, store.key, options));
  return wrapper;
}

function contextSection(label, value, options = {}) {
  const section = el('section', 'context-section');
  section.append(el('h3', '', label));
  if (value == null) section.append(el('p', 'context-note', 'Not saved in this record.'));
  else section.append(rich(value, options));
  return section;
}

function tokenUsage(value) {
  if (!value) return '';
  return [
      ['input_tokens', 'input'],
      ['output_tokens', 'output'],
      ['cached_input_tokens', 'cached input']
    ]
    .filter(([key]) => Number.isFinite(value[key])).map(([key, label]) => `${value[key].toLocaleString()} ${label}`).join(' · ');
}

function drawContext(panel) {
  const wrap = el('div', 'context-view'),
    interaction = currentInteraction();
  const heading = el('div', 'context-heading');
  heading.append(el('h3', '', 'Model context'), el('span', '', interaction?.relation || 'No interaction selected'));
  wrap.append(heading);
  if (!interaction) wrap.append(empty('No model context recorded', 'Saved model inputs, responses and tool feedback will appear here.'));
  else {
    const view = interaction.view,
      meta = el('div', 'context-meta');
    for (const text of [view.role, view.model, clock(interaction.raw.timestamp), view.step != null ? `Step ${view.step}` : ''])
      if (text) meta.append(el('span', '', text));
    wrap.append(meta);
    if (view.note) wrap.append(el('p', 'context-note', view.note));
    const session = store.sessions.find(item => item.session_id === view.session && item.episode_id === interaction.raw.episode_id);
    const usage = tokenUsage(session?.usage);
    if (usage) {
      const box = el('div', 'session-usage', 'Session total · ' + usage + ' tokens');
      box.append(el('br'), el('small', '', 'Session usage cannot be attributed to this individual tool decision.'));
      wrap.append(box);
    } else if (tokenUsage(view.usage)) wrap.append(el('div', 'session-usage', 'Recorded call usage · ' + tokenUsage(view.usage) + ' tokens'));
    if (view.input_image_context?.length) {
      const metadata = el('details', 'source-details');
      metadata.append(el('summary', '', 'Model input image provenance metadata'),
        el('pre', '', JSON.stringify(view.input_image_context, null, 2)));
      wrap.append(metadata);
    }
    wrap.append(contextSection('Model input', view.input, {
        imageContext: view.input_image_context || []
      }),
      contextSection('Model output', view.output));
    if (view.messages?.length) wrap.append(contextSection('Model notes', view.messages));
    if (view.feedback?.length) wrap.append(contextSection('Recorded tool results', view.feedback));
  }
  if (store.methodState?.emerge) {
    const plan = store.methodState.emerge;
    const section = el('section', 'context-section');
    section.append(el('h3', '', 'Task plan & local recovery'), el('p', 'context-note', `Recorded plan · Revision ${plan.revision ?? '—'} · ${plan.mode || 'Mode not recorded'}`));
    for (const step of plan.steps || []) {
      const node = el('div', 'plan-step' + (step.status === 'active' ? ' current' : ''));
      node.append(el('strong', '', `${step.status || 'Status not recorded'} · ${step.target_change || 'Plan step'}`));
      if (step.evidence) node.append(el('p', '', step.evidence));
      if (step.criteria?.length) node.append(el('p', '', 'Completion criteria: ' + step.criteria.join('; ')));
      section.append(node);
    }
    if (plan.recovery_stack?.length) section.append(rich(plan.recovery_stack));
    wrap.append(section);
  }
  if (store.methodState?.code_session?.budget) wrap.append(contextSection('Code session budget · Latest saved state', store.methodState.code_session.budget));
  panel.append(wrap);
}

function artifactReferences() {
  const refs = new Map();
  for (const item of store.activity)
    for (const ref of item.attachments || []) {
      if (!refs.has(ref.artifact_ref)) refs.set(ref.artifact_ref, {
        ...ref,
        sourceTitle: item.title
      });
    }
  for (const ref of collectAttachments(store.manifest))
    if (!refs.has(ref.artifact_ref)) refs.set(ref.artifact_ref, {
      ...ref,
      sourceTitle: 'Experiment manifest'
    });
  return [...refs.values()];
}

function drawArtifacts(panel) {
  const wrap = el('div', 'artifact-view'),
    refs = artifactReferences();
  const filtered = refs.filter(ref => [ref.artifact_ref, ref.sourceTitle].join(' ').toLowerCase().includes(state.search));
  const videos = store.media.filter(file => (!store.episode || file.episode === store.episode) && [file.path, file.episode].join(' ').toLowerCase().includes(state.search));
  const heading = el('div', 'context-heading');
  heading.append(el('h3', '', 'Saved artifacts'), el('span', '', `${filtered.length} attachments · ${videos.length} recordings`));
  wrap.append(heading, el('p', 'context-note', 'Attachments referenced by the loaded event window. Original files remain in the experiment directory.'));
  if (!filtered.length && !videos.length) wrap.append(empty(state.search ? 'No matching artifacts' : 'No saved artifacts in this window', 'References will appear when an event links to an attachment or recording.'));
  for (const ref of filtered) {
    const row = el('div', 'artifact-row');
    row.append(el('span', 'artifact-icon', /\.(png|jpe?g|webp)$/i.test(ref.artifact_ref) ? '▧' : '▤'));
    const content = el('div');
    content.append(el('strong', '', ref.artifact_ref.split('/').at(-1)), el('small', '', ref.sourceTitle || 'Recorded attachment'));
    const link = el('a', '', 'Open');
    link.href = fileURL(store.key, ref.artifact_ref);
    link.target = '_blank';
    link.rel = 'noopener';
    row.append(content, link);
    wrap.append(row);
  }
  for (const file of videos) {
    const row = el('div', 'artifact-row'),
      content = el('div'),
      button = el('button', 'button small', 'Play');
    row.append(el('span', 'artifact-icon', '▷'));
    content.append(el('strong', '', file.path.split('/').at(-1)), el('small', '', [file.episode, file.cameras?.map(camera => cameraNames[camera] || camera).join(' / ')].filter(Boolean).join(' · ')));
    button.addEventListener('click', () => showMedia(file.path));
    row.append(content, button);
    wrap.append(row);
  }
  panel.append(wrap);
}

function inspectorTabs(item) {
  return item.cell ? [
    ['code', 'Code'],
    ['output', 'Output'],
    ['evidence', 'Evidence']
  ] : item.interaction ? [
    ['input', 'Input'],
    ['output', 'Output'],
    ['evidence', 'Evidence']
  ] : [
    ['record', 'Record'],
    ['output', 'Output'],
    ['evidence', 'Evidence']
  ];
}

function drawInspector() {
  const item = selectedItem(),
    root = $('inspector-content');
  const signature = JSON.stringify([store.key, item?.id, item?.status, item?.view, item?.cell, state.detailTab]);
  if (signature === state.inspectorSignature) return;
  state.inspectorSignature = signature;
  root.replaceChildren();
  if (!item) {
    const block = empty('A closer look at every action', 'Select an event to inspect its inputs, output and recorded evidence.', 'inspector-empty');
    block.prepend(el('span', 'empty-symbol', '◎'));
    root.append(block);
    return;
  }
  const summary = el('div', 'selection-summary'),
    title = el('div', 'selection-title');
  title.append(el('strong', item.cell ? 'selection-type' : '', item.title || 'Recorded event'));
  if (item.status) title.append(el('span', 'status-badge' + (/error|fail/i.test(item.status) ? ' error' : ''), item.status));
  const meta = el('div', 'selection-meta');
  const info = [actorName(item), item.cell?.before != null && item.cell?.after != null ? `Steps ${item.cell.before} → ${item.cell.after}` :
    item.step != null ? `Step ${item.step}` : '', clock(item.timestamp)
  ];
  for (const text of info.filter(Boolean)) meta.append(el('span', '', text));
  summary.append(title, meta);
  root.append(summary);
  const tabs = inspectorTabs(item),
    tablist = el('div', 'inspector-tabs');
  if (!tabs.some(([id]) => id === state.detailTab)) state.detailTab = tabs[0][0];
  tablist.setAttribute('role', 'tablist');
  tablist.setAttribute('aria-label', 'Event detail information');
  for (const [id, label] of tabs) {
    const button = el('button', 'inspector-tab' + (state.detailTab === id ? ' active' : ''), label);
    button.setAttribute('role', 'tab');
    button.setAttribute('aria-selected', String(state.detailTab === id));
    button.addEventListener('click', () => {
      state.detailTab = id;
      state.inspectorSignature = '';
      drawInspector();
    });
    tablist.append(button);
  }
  root.append(tablist);
  const content = el('section', 'detail-section');
  if (state.detailTab === 'code') {
    content.append(el('pre', 'code-block', item.cell.code));
    if (item.cell.restarted) content.append(el('p', 'detail-description', 'Python worker restarted. Persistent session state may have been lost.'));
    addCellReceipt(content, item.cell);
    addCellEvidence(content, item.cell, true);
  } else if (state.detailTab === 'input') {
    content.append(el('h3', '', 'Recorded model input'));
    content.append(item.interaction.input == null ? el('p', 'detail-description', 'No model input saved in this record.') :
      rich(item.interaction.input, {
        imageContext: item.interaction.input_image_context || []
      }));
    if (item.interaction.input_image_context?.length) {
      const details = el('details', 'source-details');
      details.append(el('summary', '', 'Input image context metadata'), el('pre', '', JSON.stringify(item.interaction.input_image_context, null, 2)));
      content.append(details);
    }
  } else if (state.detailTab === 'output') {
    drawOutput(content, item);
  } else if (state.detailTab === 'evidence') {
    if (item.cell) {
      addCellReceipt(content, item.cell);
      addCellEvidence(content, item.cell);
      if (item.cell.calls != null) {
        content.append(el('h3', '', 'Recorded API & primitive calls'));
        content.append(item.cell.calls.length ? rich(item.cell.calls) : el('p', 'detail-description', 'No robot API calls in this cell.'));
      } else content.append(el('p', 'detail-description', 'This older record has no primitive trace. Source code alone does not establish executed calls.'));
    } else {
      content.append(el('h3', '', item.interaction ? 'Images referenced by this interaction' : 'Recorded image evidence'));
      const images = item.images || [];
      if (images.length) {
        const grid = el('div', 'camera-grid');
        grid.append(...images.map(image => cameraTile(image, image.label || 'Recorded image · Source not recorded')));
        content.append(grid);
      } else content.append(el('p', 'detail-description', 'No image association saved for this event. Observation cameras are shown separately in the workbench.'));
      const attachments = item.attachments || [];
      if (attachments.length) content.append(contextSection('Attachments', attachments));
    }
  } else {
    if (item.summary) content.append(el('p', 'detail-description', item.summary));
    const value = item.view?.content ?? item.raw?.data;
    content.append(value == null ? el('p', 'detail-description', 'No additional event content recorded.') : rich(value));
  }
  root.append(content);
  const metadata = el('section', 'detail-section'),
    list = el('dl', 'detail-metadata');
  for (const [label, value] of [
      ['Actor', actorName(item)],
      ['Time', formatDate(item.timestamp)],
      ['Trajectory', item.episode],
      ['Model', item.interaction?.model || item.view?.model],
      ['Duration', Number.isFinite(item.view?.duration_ms ?? item.raw?.data?.duration_ms) ? duration(item.view?.duration_ms ?? item.raw?.data?.duration_ms) : null]
    ]) {
    if (value == null || value === '') continue;
    list.append(el('dt', '', label), el('dd', '', String(value)));
  }
  metadata.append(list);
  root.append(metadata);
  const source = el('details', 'source-details'),
    copy = el('button', 'copy-button', 'Copy source JSON');
  source.append(el('summary', '', 'Source record & identifiers'), copy,
    el('pre', '', JSON.stringify(item.interaction?.sources || item.sources || item.raw, null, 2)));
  copy.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(JSON.stringify(item.interaction?.sources || item.sources || item.raw, null, 2));
      copy.textContent = 'Copied';
    } catch {
      copy.textContent = 'Select and copy the source below';
    }
  });
  root.append(source);
}

function drawOutput(content, item) {
  if (item.cell) {
    content.append(el('h3', '', 'Execution feedback'));
    const cell = item.cell;
    const output = [cell.stdout, cell.stderr, cell.value != null ? 'Final expression: ' + plainText(cell.value) : '',
      cell.error ? plainText(cell.error) : ''
    ].filter(Boolean).join('\n');
    content.append(el('pre', 'output-block', output || 'No explicit text output recorded.'));
    addCellReceipt(content, cell);
    const images = cell.images || [];
    content.append(el('p', 'detail-description', cell.images_known ? `${cell.image_count ?? images.length} ${cell.image_kind === 'requested' ? 'images requested by this cell. These may differ from the model input context.' : 'images returned to the model as feedback.'}` :
      'This older record does not associate feedback images with cells. A missing association does not mean zero images.'));
    if (images.length) {
      const grid = el('div', 'camera-grid');
      grid.append(...images.map((image, index) => cameraTile(image, `${cell.image_kind === 'requested' ? 'Requested' : 'Feedback'} image ${index + 1}`)));
      content.append(grid);
    }
  } else if (item.interaction) {
    content.append(el('h3', '', 'Recorded model output'));
    content.append(item.interaction.output == null ? el('p', 'detail-description', item.status === 'Awaiting response' ? 'Awaiting the model response.' : 'No model output saved in this record.') : rich(item.interaction.output));
    if (item.interaction.feedback?.length) content.append(contextSection('Tool results · Execution feedback', item.interaction.feedback));
    if (item.interaction.error) content.append(el('pre', 'output-block negative', plainText(item.interaction.error)));
    if (tokenUsage(item.interaction.usage) && !item.interaction.native) content.append(el('p', 'detail-description', 'Recorded call usage · ' + tokenUsage(item.interaction.usage) + ' tokens'));
    if (item.interaction.native) content.append(el('p', 'detail-description', 'Token usage is reported per session. See Context for the saved session total.'));
  } else {
    const data = item.raw?.data || {};
    const output = data.output_ref ?? item.view?.output ?? item.view?.content;
    content.append(el('h3', '', 'Recorded execution output'));
    if (output != null) content.append(rich(output));
    else if (data.error) content.append(el('pre', 'output-block negative', plainText(data.error)));
    else content.append(el('p', 'detail-description', 'No explicit output saved for this event. Open Record for its saved contents.'));
  }
}

function addCellReceipt(content, cell) {
  const receipt = el('div', 'receipt-card');
  const icon = el('span', 'receipt-icon', cell.error ? '!' : '✓');
  const message = el('div');
  message.append(el('strong', '', cell.controls != null ? `${cell.controls} control ${cell.controls === 1 ? 'step' : 'steps'} recorded` : 'Execution step range not recorded'));
  message.append(el('p', '', cell.before != null && cell.after != null ? `Native steps ${cell.before} → ${cell.after}. Counts come from recorded execution receipts.` :
    'Recorded API calls and control step counts are independent.'));
  receipt.append(icon, message);
  content.append(receipt);
  if (cell.interaction) {
    const button = el('button', 'button small', 'View linked model interaction');
    button.style.marginTop = '9px';
    button.addEventListener('click', () => {
      const match = store.activity.find(item => item.interaction && item.raw.event_id === cell.interaction.event_id && item.episode === cell.episode);
      if (match) selectEvent(match);
    });
    content.append(button);
  }
}

function addCellEvidence(content, cell, compact = false) {
  const frames = [
      ['Before execution', cell.before],
      ['After execution', cell.after]
    ]
    .map(([label, step]) => ({
      label,
      frame: step == null ? null : store.frames.find(frame => frame.episode === cell.episode && frame.step === step)
    }));
  const available = frames.filter(item => item.frame?.images?.length);
  const section = el('section', 'context-section');
  section.append(el('h3', '', 'Observation evidence'));
  if (available.length) {
    const grid = el('div', 'evidence-grid');
    for (const {
        label,
        frame
      }
      of available) grid.append(cameraTile(frame.images[0], `${label} · Step ${frame.step}`));
    section.append(grid);
  } else section.append(el('p', 'detail-description', 'Exact before/after observation frames are not available in the loaded history window.'));
  if (!compact) section.append(el('p', 'detail-description', 'These are recorded scene observations, separately from images requested by or returned to the model.'));
  content.append(section);
}

async function showMedia(path = null) {
  const key = store.key;
  if (!key) return;
  const dialog = $('media-dialog'),
    root = $('media-content');
  root.replaceChildren(el('p', 'muted', 'Loading saved recordings…'));
  if (!dialog.open) dialog.showModal();
  try {
    const result = await api('/api/media', {
      run: key
    });
    if (key !== store.key || !dialog.open) return;
    store.media = result.files || [];
    const files = store.media.filter(file => (!path || file.path === path) && (!store.episode || file.episode === store.episode));
    root.replaceChildren();
    if (!files.length) root.append(empty('No recordings saved yet', 'Completed video exports appear here. Camera observations are available independently.'));
    for (const file of files) {
      const card = el('section', 'media-card'),
        video = el('video'),
        speed = el('select');
      card.append(el('h3', '', file.path));
      if (file.cameras?.length) card.append(el('p', '', file.cameras.map(camera => cameraNames[camera] || camera).join(' / ') + ' · Synchronized recording'));
      video.controls = true;
      video.preload = 'metadata';
      video.src = fileURL(key, file.path);
      video.addEventListener('error', () => card.append(el('p', 'negative', 'Video unavailable in this recording.')), {
        once: true
      });
      speed.setAttribute('aria-label', 'Recording playback speed');
      for (const rate of [.25, .5, 1, 1.5, 2]) speed.append(new Option(`${rate}× speed`, String(rate)));
      speed.value = '1';
      speed.addEventListener('change', () => video.playbackRate = Number(speed.value));
      card.append(video, speed);
      root.append(card);
    }
    state.activitySignature = '';
    if (state.tab === 'artifacts') drawActivity();
  } catch (error) {
    if (key === store.key && dialog.open) root.replaceChildren(empty('Could not load recordings', error.message));
  }
}

function render() {
  drawHeader();
  drawRuns();
  drawFilters();
  drawCameras();
  drawTimeline();
  drawActivity();
  drawInspector();
}

$('run-search').addEventListener('input', event => {
  state.runSearch = event.target.value.trim().toLowerCase();
  drawRuns();
});
$('clear-method').addEventListener('click', () => {
  state.method = '';
  drawMethods();
  drawRuns();
  updateURL();
});
$('activity-search').addEventListener('input', event => {
  state.search = event.target.value.trim().toLowerCase();
  drawActivity();
});
$('actor-filter').addEventListener('change', event => {
  state.actor = event.target.value;
  drawFilters();
  drawActivity();
});
$('episode-filter').addEventListener('change', event => selectRun(store.key, event.target.value));
$('reset-filters').addEventListener('click', () => {
  state.actor = '';
  if (store.episode) void selectRun(store.key);
  else {
    drawFilters();
    drawActivity();
  }
});
$('filters').addEventListener('keydown', event => {
  if (event.key === 'Escape') {
    $('filters').open = false;
    $('filters').querySelector('summary').focus();
  }
});
document.addEventListener('click', event => {
  if (!$('filters').contains(event.target)) $('filters').open = false;
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && !$('image-dialog').open && !$('media-dialog').open) $('inspector').classList.remove('open');
});
for (const button of document.querySelectorAll('[data-tab]')) {
  button.addEventListener('click', () => {
    state.tab = button.dataset.tab;
    state.activitySignature = '';
    drawActivity();
  });
  button.addEventListener('keydown', event => {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    event.preventDefault();
    const tabs = [...document.querySelectorAll('[data-tab]')],
      index = tabs.indexOf(button);
    const next = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : (index + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
    tabs[next].click();
    tabs[next].focus();
  });
}
$('close-inspector').addEventListener('click', () => $('inspector').classList.remove('open'));
$('pause-updates').addEventListener('click', () => store.setPaused(!store.paused));
$('frame-select').addEventListener('change', event => {
  state.frame = event.target.value;
  state.frameRelation = '';
  state.follow = false;
  state.selected = null;
  drawCameras();
  drawTimeline();
  drawActivity();
  drawInspector();
});
for (const [id, delta] of [
    ['previous-frame', -1],
    ['next-frame', 1]
  ]) $(id).addEventListener('click', () => {
  const index = store.frames.findIndex(frame => frame.id === currentFrame()?.id);
  const frame = store.frames[index + delta];
  if (!frame) return;
  state.frame = frame.id;
  state.frameRelation = '';
  state.follow = false;
  state.selected = null;
  drawCameras();
  drawTimeline();
  drawActivity();
  drawInspector();
});
$('follow-frame').addEventListener('click', () => {
  state.follow = true;
  state.frameRelation = '';
  state.position = 1;
  drawCameras();
  drawTimeline();
});
$('timeline-scrubber').addEventListener('input', event => {
  state.position = Number(event.target.value) / 1000;
  state.follow = false;
  state.frameRelation = '';
  state.selected = null;
  const data = timelineData(),
    target = data.start + data.span * state.position;
  const nearest = store.frames.length ? store.frames.reduce((best, frame) => {
    const value = data.timed ? new Date(frame.event.timestamp).getTime() : frame.event.sequence;
    const bestValue = data.timed ? new Date(best.event.timestamp).getTime() : best.event.sequence;
    return Math.abs(value - target) < Math.abs(bestValue - target) ? frame : best;
  }) : null;
  if (nearest) state.frame = nearest.id;
  drawCameras();
  drawTimeline();
  drawActivity();
  drawInspector();
});
$('recordings').addEventListener('click', () => showMedia());
$('full-image').addEventListener('error', () => {
  $('full-image').hidden = true;
  $('image-error').hidden = false;
});
for (const button of document.querySelectorAll('.close-dialog')) button.addEventListener('click', () => button.closest('dialog').close());
for (const dialog of document.querySelectorAll('dialog')) dialog.addEventListener('click', event => {
  if (event.target !== dialog) return;
  const rect = dialog.getBoundingClientRect();
  if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) dialog.close();
});
$('media-dialog').addEventListener('close', () => {
  for (const video of $('media-content').querySelectorAll('video')) video.pause();
});
window.addEventListener('resize', () => drawTimeline());
window.addEventListener('pagehide', () => store.stop(), {
  once: true
});
store.addEventListener('change', render);
store.addEventListener('runs', () => {
  drawMethods();
  drawRuns();
});

async function start() {
  const params = new URLSearchParams(location.search);
  state.method = params.get('method') || '';
  drawMethods();
  render();
  try {
    const runs = await store.discover();
    const requested = params.get('run');
    const key = requested || runs[0]?.key;
    if (key) await selectRun(key, params.get('episode') || '');
    else render();
  } catch {
    render();
  }
  store.start();
}

void start();
