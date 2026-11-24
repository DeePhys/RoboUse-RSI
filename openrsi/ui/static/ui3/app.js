import {
  METHODS,
  api,
  methodOf,
  taskTitle,
  benchmarkName,
  executionLabel,
  outcomeLabel,
  formatDate,
  el
} from '/ui-shared/data.js';

const $ = id => document.getElementById(id);
const state = {
  campaigns: [],
  runs: [],
  campaign: null,
  detail: null,
  unavailableCampaign: null,
  method: '',
  search: '',
  phase: '',
  outcome: '',
  tab: location.hash === '#compare' ? 'evaluation' : 'trials',
  selected: null,
  artifact: null,
  root: '',
  errors: [],
  loading: true,
  generation: 0
};
const PHASES = {
  playground: 'Playground',
  test: 'Test',
  trial: 'Trial',
  standalone: 'Run record'
};
const RUNNING = new Set(['running', 'starting', 'cancelling']);
const params = new URLSearchParams(location.search);
let requestedCampaign = params.get('campaign');
const text = value => value === undefined || value === null || value === '' ? '—' : String(value);
const human = value => {
  const s = text(value).replace(/_+/g, ' ');
  return s === '—' ? s : s.charAt(0).toUpperCase() + s.slice(1);
};
const method = value => methodOf({
  experiment: {
    method: value || ''
  }
});
const benchmark = value => benchmarkName({
  experiment: {
    benchmark: value || ''
  }
});
const clear = element => element.replaceChildren();
const array = value => Array.isArray(value) ? value : [];
const node = (tag, cls, value) => el(tag, cls, value);

function button(label, cls, action) {
  const b = node('button', cls, label);
  b.type = 'button';
  b.addEventListener('click', action);
  return b;
}

function shortHash(value) {
  return typeof value === 'string' ? value.slice(0, 10) : '';
}

function duration(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return '—';
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ${Math.floor(seconds % 60)}s`;
  return `${Math.floor(seconds / 3600)}h ${Math.floor(seconds % 3600 / 60)}m`;
}

function outcomeKey(trial) {
  if (trial.status === 'error') return 'error';
  if (RUNNING.has(trial.status)) return 'running';
  if (trial.success === true) return 'success';
  if (trial.success === false) return 'unsuccessful';
  return 'unscored';
}

function outcomeText(trial) {
  return {
    error: 'Execution error',
    running: 'Running',
    success: 'Succeeded',
    unsuccessful: 'Unsuccessful',
    unscored: 'Not evaluated'
  } [outcomeKey(trial)];
}

function outcomeBadge(trial) {
  return node('span', `outcome ${outcomeKey(trial)}`, outcomeText(trial));
}

function benchmarkOutcomeBadge(trial) {
  return node('span', `outcome ${trial.success === true ? 'success' : trial.success === false ? 'unsuccessful' : ''}`, outcomeLabel(trial.success));
}

function safeJSON(value) {
  try {
    return JSON.stringify(value, null, 2);
  } catch (_) {
    return String(value);
  }
}

function empty(container, title, description, symbol = '◇') {
  clear(container);
  const wrap = node('div', 'empty-state');
  wrap.append(node('span', 'empty-symbol', symbol), node('strong', '', title), node('span', '', description));
  container.append(wrap);
}

function facts(entries) {
  const dl = node('dl', 'facts');
  for (const [label, value] of entries) {
    if (value === undefined || value === null || value === '') continue;
    dl.append(node('dt', '', label));
    const dd = node('dd');
    if (value instanceof Node) dd.append(value);
    else dd.textContent = text(value);
    dl.append(dd);
  }
  return dl;
}

function section(title, cls = '') {
  const sec = node('section', `inspector-section ${cls}`);
  if (title) sec.append(node('h3', '', title));
  return sec;
}

function rawDetails(title, value) {
  const d = node('details');
  d.append(node('summary', '', title), node('pre', 'raw-json', safeJSON(value)));
  return d;
}

function sourceTrials() {
  return state.unavailableCampaign ? [] : state.detail ? array(state.detail.trials) : state.runs.map(runTrial);
}

function runTrial(row) {
  const m = row.manifest || {},
    r = row.result || {},
    args = m.metadata?.arguments || {},
    direct = m.metadata || {};
  const created = new Date(m.created_at),
    updated = new Date(r.updated_at);
  const status = r.execution?.status || 'incomplete';
  return {
    key: row.key,
    run: row.key,
    title: m.name || row.key,
    task: m.experiment?.task,
    method: m.experiment?.method,
    benchmark: m.experiment?.benchmark,
    seed: m.experiment?.seed,
    layout: direct.layout ?? args.layout,
    status,
    success: typeof r.task?.success === 'boolean' ? r.task.success : null,
    phase: 'standalone',
    created_at: m.created_at,
    result: r,
    manifest: m,
    duration_s: !RUNNING.has(status) && Number.isFinite(created.getTime()) && Number.isFinite(updated.getTime()) && updated >= created ? (updated - created) / 1000 : null
  };
}

function trials() {
  return sourceTrials().filter(t => !state.method || method(t.method).id === state.method);
}

function publications() {
  return state.detail ? array(state.detail.publications) : [];
}

function allArtifacts() {
  return publications().flatMap((snapshot, snapshotIndex) => array(snapshot.files).map((file, fileIndex) => ({
    snapshot,
    snapshotIndex,
    file,
    fileIndex
  })));
}

function matchedTrials() {
  const q = state.search.toLowerCase().trim();
  return trials().filter(t => (!state.phase || t.phase === state.phase) && (!state.outcome || outcomeKey(t) === state.outcome) && (!q || [t.key, t.task, t.stage, t.method, method(t.method).label, t.benchmark, benchmark(t.benchmark), t.run, t.layout, t.seed, outcomeText(t)].join(' ').toLowerCase().includes(q)));
}

function scoreOf(rows) {
  const scored = rows.filter(t => typeof t.success === 'boolean');
  return {
    total: rows.length,
    scored: scored.length,
    success: scored.filter(t => t.success).length,
    errors: rows.filter(t => t.status === 'error').length,
    running: rows.filter(t => RUNNING.has(t.status)).length,
    unscored: rows.filter(t => typeof t.success !== 'boolean').length
  };
}

function scoreTrack(success, total) {
  const track = node('div', 'score-track');
  const fill = node('span');
  fill.style.width = total ? `${success / total * 100}%` : '0%';
  track.append(fill);
  track.setAttribute('role', 'img');
  track.setAttribute('aria-label', `${success} successful out of ${total} scored`);
  return track;
}

function renderMethods() {
  const counts = new Map();
  for (const t of sourceTrials()) {
    const id = method(t.method).id;
    counts.set(id, (counts.get(id) || 0) + 1);
  }
  clear($('methods'));
  for (const m of METHODS) {
    const b = button('', `method-button${state.method === m.id ? ' active' : ''}`, () => {
      state.method = state.method === m.id ? '' : m.id;
      state.selected = null;
      render();
    });
    b.setAttribute('aria-pressed', String(state.method === m.id));
    b.append(node('span', 'method-check', state.method === m.id ? '✓' : ''), node('span', '', m.label));
    if (counts.get(m.id)) b.append(node('span', 'method-count', String(counts.get(m.id))));
    $('methods').append(b);
  }
  $('clear-method').hidden = !state.method;
  const mobile = $('mobile-method');
  clear(mobile);
  const all = node('option', '', 'All methods');
  all.value = '';
  mobile.append(all);
  const available = [...METHODS];
  for (const trial of sourceTrials()) {
    const candidate = method(trial.method);
    if (candidate.id && !available.some(m => m.id === candidate.id)) available.push(candidate);
  }
  for (const m of available) {
    const option = node('option', '', m.label);
    option.value = m.id;
    mobile.append(option);
  }
  mobile.value = state.method;
}

function renderCampaigns() {
  clear($('campaign-list'));
  $('campaign-count').textContent = String(state.campaigns.length);
  for (const item of state.campaigns) {
    const b = button('', `campaign-item${state.campaign === item.key ? ' active' : ''}`, () => selectCampaign(item.key));
    b.append(node('strong', '', item.name || item.key), node('small', '', `${item.trial_count || 0} trials · ${executionLabel(item.status)}`));
    b.setAttribute('aria-pressed', String(state.campaign === item.key));
    $('campaign-list').append(b);
  }
  if (!state.campaigns.length) $('campaign-list').append(node('p', 'sidebar-empty', 'No campaign reports in this workspace.'));
  const independent = button('', `campaign-item${state.campaign === null ? ' active' : ''}`, () => selectCampaign(null));
  independent.append(node('strong', '', 'Recorded experiments'), node('small', '', `${state.runs.length} runs · No phase grouping`));
  independent.setAttribute('aria-pressed', String(state.campaign === null));
  $('campaign-list').append(independent);
  const mobile = $('mobile-campaign');
  clear(mobile);
  const collection = node('option', '', 'Recorded experiments');
  collection.value = 'runs:';
  mobile.append(collection);
  for (const item of state.campaigns) {
    const option = node('option', '', item.name || item.key);
    option.value = `campaign:${item.key}`;
    mobile.append(option);
  }
  if (state.unavailableCampaign && !state.campaigns.some(c => c.key === state.unavailableCampaign)) {
    const missing = node('option', '', 'Unavailable campaign');
    missing.value = `campaign:${state.unavailableCampaign}`;
    mobile.append(missing);
  }
  mobile.value = state.campaign === null ? 'runs:' : `campaign:${state.campaign}`;
}

function renderHeading() {
  const d = state.detail;
  const title = state.unavailableCampaign ? 'Campaign unavailable' : d?.name || (state.loading ? 'Loading research records…' : 'Recorded experiments');
  $('title').textContent = title;
  $('breadcrumb-title').textContent = title;
  document.title = `${title} · RoboUse-RSI · UI 3.0`;
  const benchmarks = [...new Set((d ? array(d.benchmarks) : trials().map(t => t.benchmark)).filter(Boolean))];
  $('benchmark').textContent = benchmarks.map(benchmark).join(' · ');
  $('benchmark').hidden = !benchmarks.length;
  const methods = [...new Set((d ? array(d.methods) : trials().map(t => t.method)).filter(Boolean).map(v => method(v).label))];
  $('heading-method').textContent = state.method ? method(state.method).label : methods.length === 1 ? methods[0] : `${methods.length} methods`;
  $('heading-method').hidden = !methods.length && !state.method;
  $('subtitle').textContent = state.unavailableCampaign ? `The requested campaign could not be read: ${state.unavailableCampaign}` : d ? 'Explore, trace frozen knowledge, and evaluate recorded benchmark outcomes.' : 'Inspect run records across methods. Campaign phases and knowledge linkage are shown only when recorded.';
  $('campaign-status').hidden = !d;
  $('campaign-status').textContent = d ? executionLabel(d.status) : '';
  $('campaign-status').className = `status-pill ${RUNNING.has(d?.status) ? 'running' : d?.status === 'error' ? 'error' : ''}`;
  const notice = $('notice');
  notice.hidden = (!!d && !d.truncated) || state.loading;
  clear(notice);
  notice.classList.toggle('information', !d?.truncated && !state.unavailableCampaign);
  if (state.unavailableCampaign) notice.textContent = 'The requested campaign remains selected. Choose another campaign or the recorded experiment collection.';
  else if (d?.truncated) notice.textContent = 'Partial history · Counts and evaluation rates describe loaded records only. Additional records exceed the display limit.';
  else {
    notice.append(node('span', '', state.campaigns.length ? 'Run collection · Showing recorded experiments.' : 'No campaigns found · Showing recorded experiments.'));
    const why = node('details');
    why.append(node('summary', '', 'About this view'), node('p', 'notice-description', 'No campaign reports found for this collection. Existing experiments remain available; no Playground → Test relationship or frozen knowledge is inferred from their names. Open a recorded campaign to inspect its declared stages and snapshots.'));
    notice.append(why);
  }
  $('source-note').textContent = d ? `Campaign · ${d.key}` : 'Source · Recorded experiment manifests and results';
  $('source-note').title = state.root;
  renderErrors();
}

function renderErrors() {
  const errors = [...state.errors, ...array(state.detail?.errors)];
  const target = $('error');
  clear(target);
  target.hidden = !errors.length;
  if (!errors.length) return;
  target.append(node('span', '', `${errors.length} record${errors.length === 1 ? '' : 's'} could not be fully read.`));
  const details = node('details');
  details.append(node('summary', '', 'Read details'));
  const ul = node('ul');
  for (const e of errors) ul.append(node('li', '', typeof e === 'string' ? e : `${e.campaign || e.run || e.trial || e.publication || 'Record'}: ${e.error || safeJSON(e)}`));
  details.append(ul);
  target.append(details);
}

function renderPhases() {
  const parent = $('phases');
  clear(parent);
  parent.hidden = !!state.unavailableCampaign;
  if (state.unavailableCampaign) return;
  const rows = trials(),
    snapshots = publications(),
    stages = array(state.detail?.stages);
  const write = rows.filter(t => t.phase === 'playground'),
    read = rows.filter(t => t.phase === 'test');
  const writeConfigured = stages.some(s => s.knowledge?.access === 'write'),
    readConfigured = stages.some(s => s.knowledge?.access === 'read');
  const cards = state.detail ? [{
    title: 'Playground',
    subtitle: write.length ? `${write.filter(t => !RUNNING.has(t.status)).length} / ${write.length} trials finished` : writeConfigured ? 'Configured · Awaiting trials' : 'No write stage recorded',
    icon: '▷',
    available: write.length > 0 || writeConfigured,
    selected: state.phase === 'playground',
    action: () => phaseFilter('playground')
  }, {
    title: 'Knowledge snapshot',
    subtitle: snapshots.length ? `${snapshots.filter(s => s.frozen).length} verified · ${snapshots.length} published` : 'No snapshots recorded',
    icon: '▱',
    available: snapshots.some(s => s.frozen),
    selected: state.selected?.type === 'snapshot',
    action: () => snapshots.length ? selectSnapshot(0) : setTab('knowledge')
  }, {
    title: 'Test',
    subtitle: read.length ? `${read.length} trials · Read-only knowledge` : readConfigured ? 'Configured · Awaiting trials' : 'No read stage recorded',
    icon: '♧',
    available: read.length > 0 || readConfigured,
    selected: state.phase === 'test',
    action: () => phaseFilter('test')
  }] : [{
    title: 'Recorded experiments',
    subtitle: `${rows.length} runs in this view`,
    icon: '▱',
    available: rows.length > 0,
    action: () => {
      state.phase = '';
      $('phase-filter').value = '';
      setTab('trials');
    }
  }, {
    title: 'Campaign linkage',
    subtitle: 'Not grouped in this view',
    icon: '◇',
    available: false,
    action: () => setTab('knowledge')
  }, {
    title: 'Benchmark outcomes',
    subtitle: `${scoreOf(rows).scored} scored run records`,
    icon: '▥',
    available: scoreOf(rows).scored > 0,
    action: () => setTab('evaluation')
  }];
  cards.forEach((card, i) => {
    if (i) parent.append(node('span', 'phase-connector'));
    const b = button('', `phase-card${card.available ? ' available' : ''}${card.selected ? ' selected' : ''}`, card.action);
    const label = node('span', 'phase-text');
    label.append(node('strong', '', card.title), node('small', '', card.subtitle));
    b.append(node('span', 'phase-icon', card.icon), label);
    parent.append(b);
  });
}

function phaseFilter(value) {
  state.phase = state.phase === value ? '' : value;
  $('phase-filter').value = state.phase;
  setTab('trials');
}

function renderTrials() {
  const rows = matchedTrials(),
    all = trials(),
    tasks = new Set(all.map(t => t.task).filter(Boolean));
  $('trials-tab-count').textContent = all.length ? String(all.length) : '';
  $('trial-summary').textContent = `${state.detail?.truncated ? 'Loaded: ' : ''}${all.length} ${state.detail ? 'trials' : 'run records'} · ${tasks.size} ${tasks.size === 1 ? 'task' : 'tasks'}${state.method ? ` · ${method(state.method).label}` : ''}`;
  $('shown-count').textContent = `${rows.length} shown`;
  $('table-note').textContent = state.detail ? 'Select a trial to inspect its recorded result.' : 'Run-level results · Phase and knowledge associations are not inferred.';
  const filters = Number(!!state.phase) + Number(!!state.outcome);
  $('filter-count').textContent = String(filters);
  $('filter-count').hidden = !filters;
  clear($('trial-rows'));
  for (const t of rows) {
    const tr = node('tr', state.selected?.type === 'trial' && state.selected.key === t.key ? 'selected' : '');
    tr.tabIndex = 0;
    tr.setAttribute('aria-selected', String(state.selected?.type === 'trial' && state.selected.key === t.key));
    tr.addEventListener('click', () => selectTrial(t.key));
    tr.addEventListener('keydown', e => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        selectTrial(t.key);
      }
    });
    const name = node('td', 'trial-name', state.detail ? t.key : t.manifest?.run_label || t.key.split('/').at(-1));
    name.title = t.key;
    const task = node('td', 'task-cell');
    task.append(node('strong', '', human(t.task || t.title || t.key)), node('small', '', method(t.method).label));
    const layout = [t.layout !== undefined && t.layout !== null ? `L${t.layout}` : '', t.seed !== undefined && t.seed !== null ? `s${t.seed}` : ''].filter(Boolean).join(' · ');
    const phase = node('td');
    phase.append(node('span', `phase-tag ${t.phase === 'test' ? 'test' : ''}`, PHASES[t.phase] || human(t.phase)));
    const out = node('td');
    out.append(outcomeBadge(t));
    tr.append(name, task, node('td', 'muted', layout || '—'), phase, out, node('td', 'numeric muted', duration(t.duration_s)));
    $('trial-rows').append(tr);
  }
  $('trial-empty').hidden = !!rows.length;
  if (!rows.length) empty($('trial-empty'), all.length ? 'No matching trials' : 'No trial records yet', all.length ? 'Adjust the search, phase, outcome, or method filter.' : state.detail ? 'Trials will appear when this campaign records an attempt.' : 'Run experiments in this workspace to inspect their benchmark results.');
  $('trial-rows').closest('.table-scroll').hidden = !rows.length;
}

function artifactRow(artifact, active = false) {
  const {
    file,
    snapshotIndex,
    fileIndex
  } = artifact;
  const b = button('', `artifact-row${active ? ' active' : ''}`, () => selectArtifact(snapshotIndex, fileIndex));
  b.append(node('span', 'artifact-icon', /\.(py|json|yaml|yml)$/.test(file.path) ? '‹/›' : '▤'), node('span', 'artifact-label', file.path), node('span', 'artifact-meta', file.size !== undefined ? `${file.size < 1024 ? file.size + ' B' : (file.size / 1024).toFixed(1) + ' KB'}` : shortHash(file.sha256)));
  b.title = file.path;
  return b;
}

function renderKnowledge() {
  const snapshots = publications(),
    artifacts = allArtifacts();
  $('knowledge-tab-count').textContent = snapshots.length ? String(snapshots.length) : '';
  const overview = $('artifact-overview');
  clear(overview);
  if (!artifacts.length) overview.append(node('p', 'empty-copy', state.detail ? 'No frozen artifacts have been published by this campaign.' : 'Knowledge artifacts appear in campaigns with recorded publications.'));
  else {
    const list = node('div', 'artifact-list');
    for (const a of artifacts.slice(0, 3)) list.append(artifactRow(a));
    overview.append(list);
    if (artifacts.length > 3) overview.append(node('p', 'empty-copy', `${artifacts.length - 3} more artifacts in Knowledge`));
  }
  const target = $('knowledge-view');
  clear(target);
  if (!snapshots.length) {
    empty(target, 'No snapshots recorded', state.detail ? 'A snapshot appears after this campaign publishes and freezes knowledge. A freeze does not establish that the knowledge improves task success.' : 'This run collection has no recorded campaign knowledge linkage. Open a campaign with a published snapshot to inspect its content and provenance.', '▤');
    return;
  }
  const grid = node('div', 'knowledge-grid');
  snapshots.forEach((snapshot, i) => {
    const card = node('section', 'snapshot-card'),
      heading = node('div', 'snapshot-heading');
    heading.append(node('strong', '', snapshot.name || 'Knowledge snapshot'), node('span', 'badge', snapshot.frozen ? 'Verified · Frozen' : `Integrity · ${human(snapshot.integrity)}`));
    card.append(heading, node('p', 'snapshot-description', `${human(snapshot.protocol)} · ${array(snapshot.files).length} files${snapshot.truncated ? ' previewed · Partial snapshot listing' : ''}${snapshot.sha256 ? ` · ${shortHash(snapshot.sha256)}` : ''}`));
    const list = node('div', 'artifact-list');
    array(snapshot.files).forEach((file, j) => list.append(artifactRow({
      file,
      snapshotIndex: i,
      fileIndex: j
    }, state.selected?.type === 'snapshot' && state.selected.index === i && state.artifact === j)));
    if (list.childElementCount) card.append(list);
    else card.append(node('p', 'empty-copy', 'No artifact previews are available in this snapshot.'));
    card.append(button('Inspect snapshot', 'snapshot-select', () => selectSnapshot(i)));
    grid.append(card);
  });
  target.append(grid);
}

function renderEvaluation() {
  const rows = trials(),
    score = scoreOf(rows),
    overview = $('evaluation-overview');
  clear(overview);
  if (!score.scored) overview.append(node('p', 'empty-copy', 'No boolean benchmark outcomes have been recorded for these trials. Completion and model claims are not treated as task success.'));
  else {
    const headline = node('div', 'evaluation-score');
    headline.append(node('strong', '', `${Math.round(score.success / score.scored * 100)}%`), node('span', '', 'reported success'));
    overview.append(headline, node('p', 'score-note', `${state.detail ? 'All phases · ' : ''}${state.detail?.truncated ? 'Loaded records · ' : ''}${score.success} successful / ${score.scored} scored ${state.detail ? 'trials' : 'runs'}`), scoreTrack(score.success, score.scored));
  }
  const mini = node('div', 'mini-metrics');
  for (const [label, n] of [
      ['unscored', score.unscored],
      ['errors', score.errors],
      ['running', score.running]
    ]) {
    const m = node('span');
    m.append(node('strong', '', String(n)), document.createTextNode(label));
    mini.append(m);
  }
  overview.append(mini);
  const target = $('evaluation-view');
  clear(target);
  const content = node('div', 'evaluation-content');
  const metrics = node('div', 'metric-grid');
  for (const [label, n] of [
      ['Scored outcomes', score.scored],
      ['Successful', score.success],
      ['Execution errors', score.errors],
      ['Not evaluated', score.unscored]
    ]) {
    const m = node('div', 'metric');
    m.append(node('strong', '', String(n)), node('span', '', label));
    metrics.append(m);
  }
  content.append(metrics);
  content.append(node('h3', '', state.detail ? 'Recorded outcomes by phase' : 'Recorded outcomes by method'));
  const groups = new Map();
  for (const t of rows) {
    const key = state.detail ? PHASES[t.phase] || human(t.phase) : method(t.method).label;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(t);
  }
  if (!groups.size) content.append(node('p', 'empty-copy', 'Evaluation appears when trial records are available.'));
  else {
    const chart = node('div', 'group-chart');
    for (const [label, grouped] of groups) {
      const s = scoreOf(grouped),
        row = node('div', 'chart-row'),
        value = node('strong', '', s.scored ? `${Math.round(s.success / s.scored * 100)}%` : '—');
      value.append(node('small', '', `${s.success} / ${s.scored} scored`));
      row.append(node('span', '', label), scoreTrack(s.success, s.scored), value);
      chart.append(row);
    }
    content.append(chart);
  }
  content.append(node('p', 'evaluation-note', state.detail ? `${state.detail.truncated ? 'Partial history: these counts and rates describe loaded records only. ' : ''}The overview combines all phases; per-phase results are shown above. Only recorded boolean benchmark outcomes enter the success-rate denominator. Execution errors, active attempts, and unscored trials remain visible. Phase groups may have different tasks and seeds; these figures do not establish a knowledge improvement.` : 'Run-level success is read from each saved result. Multi-episode runs may report an “any success” aggregate rather than an episode-level success rate. These groups may differ in tasks, seeds, models, or budgets and are not a controlled method comparison.'));
  if (state.detail?.evaluation) content.append(rawDetails('Recorded campaign evaluation report', state.detail.evaluation));
  target.append(content);
}

function renderInspector() {
  const target = $('inspector-body');
  clear(target);
  if (state.selected?.type === 'snapshot') {
    renderSnapshotInspector(target);
    return;
  }
  const t = trials().find(t => t.key === state.selected?.key);
  $('inspector-title').textContent = 'Trial details';
  if (!t) {
    empty(target, 'Choose a record', 'Select a trial row, a knowledge snapshot, or an artifact to inspect its saved evidence.');
    return;
  }
  const identity = section('', 'full-width');
  identity.append(node('h4', '', human(t.task || t.title || t.key)));
  const tags = node('div', 'inspector-tags');
  tags.append(outcomeBadge(t), node('span', 'badge neutral', method(t.method).label));
  identity.append(tags);
  target.append(identity);
  const details = section('Recorded trial');
  details.append(facts([
    ['Trial', state.detail ? t.key : t.manifest?.run_label || t.key],
    ['Stage', t.stage],
    ['Attempt', t.attempt],
    ['Phase', PHASES[t.phase] || t.phase],
    ['Benchmark', benchmark(t.benchmark)],
    ['Task', t.task],
    ['Layout', t.layout],
    ['Seed', t.seed],
    ['Execution', executionLabel(t.status)],
    ['Duration', duration(t.duration_s)],
    ['Recorded', t.created_at ? formatDate(t.created_at) : null]
  ]));
  target.append(details);
  const result = section('Benchmark result');
  result.append(facts([
    ['Outcome', benchmarkOutcomeBadge(t)],
    ['Source', state.detail ? 'Recorded trial result' : t.result?.task?.source || 'Saved run result'],
    ['Aggregation', t.result?.task?.aggregation]
  ]));
  result.append(node('p', '', t.status === 'error' ? 'The attempt encountered an execution error. An error does not establish a negative benchmark outcome.' : typeof t.success !== 'boolean' ? 'No boolean benchmark outcome was recorded for this attempt.' : t.success ? 'The saved result reports a successful benchmark outcome.' : 'The saved result reports an unsuccessful benchmark outcome.'));
  target.append(result);
  if (t.result?.error || t.result?.execution?.reason) {
    const reason = section('Execution feedback');
    reason.append(node('pre', 'artifact-preview', text(t.result.error || t.result.execution.reason)));
    target.append(reason);
  }
  const sources = publications().filter(s => array(s.sources).includes(t.run));
  if (sources.length) {
    const sec = section('Knowledge provenance');
    sec.append(node('p', '', 'This recorded trial is a source for:'));
    const list = node('div', 'provenance-list');
    for (const s of sources) list.append(button(s.name, '', () => selectSnapshot(publications().indexOf(s))));
    sec.append(list);
    target.append(sec);
  }
  const links = section('Execution evidence', 'full-width');
  if (t.run) {
    const a = node('a', 'secondary open-run', 'Open experiment in UI 2.0');
    a.href = '/ui2/?' + new URLSearchParams({
      run: t.run
    });
    links.append(a);
  } else links.append(node('p', '', 'No readable experiment manifest is linked to this trial.'));
  if (t.result && Object.keys(t.result).length) links.append(rawDetails('Saved result · Source record', {
    run: t.run,
    result: t.result
  }));
  target.append(links);
}

function renderSnapshotInspector(target) {
  const index = state.selected.index,
    s = publications()[index];
  $('inspector-title').textContent = 'Knowledge snapshot';
  if (!s) {
    empty(target, 'Snapshot unavailable', 'This snapshot is no longer present in the current campaign records.');
    return;
  }
  const heading = section('', 'full-width');
  const tags = node('div', 'inspector-tags');
  tags.append(node('span', 'badge', s.name || 'Snapshot'), node('span', 'badge neutral', s.frozen ? 'Verified · Frozen' : `Integrity: ${s.integrity || 'unavailable'}`));
  heading.append(tags);
  target.append(heading);
  const metadata = section();
  metadata.append(facts([
    ['Protocol', human(s.protocol)],
    ['Identity', shortHash(s.sha256) || 'Not recorded'],
    ['Integrity', s.integrity],
    ['Artifacts', array(s.files).length],
    ['Source trials', array(s.sources).length]
  ]));
  target.append(metadata);
  const files = section(`Artifacts (${array(s.files).length}${s.truncated ? ' previewed' : ''})`);
  const list = node('div', 'artifact-list');
  array(s.files).forEach((file, j) => list.append(artifactRow({
    snapshot: s,
    snapshotIndex: index,
    file,
    fileIndex: j
  }, state.artifact === j)));
  if (list.childElementCount) files.append(list);
  else files.append(node('p', '', 'No file previews are available.'));
  if (s.truncated) files.append(node('p', '', 'Partial snapshot listing: additional files exceed the preview limit.'));
  target.append(files);
  const selected = array(s.files)[state.artifact ?? 0];
  if (selected) {
    const preview = section(selected.path, 'full-width');
    if (typeof selected.content === 'string') {
      preview.append(node('pre', 'artifact-preview', selected.content));
      if (selected.truncated) preview.append(node('p', '', 'Preview truncated. The content shown is a bounded excerpt of the saved file.'));
    } else preview.append(node('p', '', 'A text preview is not available for this artifact. Its recorded identity remains available below.'));
    if (selected.sha256) preview.append(facts([
      ['SHA-256', selected.sha256]
    ]));
    target.append(preview);
  }
  const provenance = section('Provenance', 'full-width');
  if (!array(s.sources).length) provenance.append(node('p', '', 'No source trial references were recorded.'));
  else {
    provenance.append(node('p', '', 'Recorded source trials:'));
    const sources = node('div', 'provenance-list');
    for (const source of s.sources) {
      const t = sourceTrials().find(t => t.run === source);
      if (t) sources.append(button(t.key, '', () => {
        setTab('trials');
        selectTrial(t.key);
      }));
      else sources.append(node('span', 'muted', source));
    }
    provenance.append(sources);
  }
  provenance.append(node('p', '', 'A verified frozen snapshot confirms fixed content, not task effectiveness. Evaluate its outcomes with independent trials and suitable controls.'));
  target.append(provenance);
  const raw = section('', 'full-width');
  raw.append(rawDetails('Snapshot identity and metadata', {
    name: s.name,
    protocol: s.protocol,
    sha256: s.sha256,
    frozen: s.frozen,
    integrity: s.integrity,
    sources: s.sources
  }));
  target.append(raw);
}

function selectTrial(key) {
  state.selected = {
    type: 'trial',
    key
  };
  state.artifact = null;
  renderTrials();
  renderPhases();
  renderInspector();
}

function selectSnapshot(index) {
  state.selected = {
    type: 'snapshot',
    index
  };
  state.artifact = 0;
  renderPhases();
  renderKnowledge();
  renderInspector();
}

function selectArtifact(index, fileIndex) {
  state.selected = {
    type: 'snapshot',
    index
  };
  state.artifact = fileIndex;
  renderPhases();
  renderKnowledge();
  renderInspector();
}

function setTab(tab) {
  state.tab = tab;
  for (const name of ['trials', 'knowledge', 'evaluation']) {
    $(`tab-${name}`).classList.toggle('active', tab === name);
    $(`tab-${name}`).setAttribute('aria-selected', String(tab === name));
    $(`tab-${name}`).tabIndex = tab === name ? 0 : -1;
    $(`view-${name}`).hidden = tab !== name;
  }
  $('overview-grid').hidden = tab !== 'trials';
  if (tab === 'trials') renderTrials();
  renderPhases();
}

function render() {
  renderMethods();
  renderCampaigns();
  renderHeading();
  renderPhases();
  renderTrials();
  renderKnowledge();
  renderEvaluation();
  const current = trials();
  if (!state.selected && current.length) state.selected = {
    type: 'trial',
    key: current[0].key
  };
  if (state.selected?.type === 'trial' && !current.some(t => t.key === state.selected.key)) state.selected = current.length ? {
    type: 'trial',
    key: current[0].key
  } : null;
  renderTrials();
  renderInspector();
  setTab(state.tab);
}
async function selectCampaign(key, updateURL = true) {
  const generation = ++state.generation;
  state.campaign = key;
  state.detail = null;
  state.unavailableCampaign = null;
  state.selected = null;
  state.artifact = null;
  state.phase = '';
  state.outcome = '';
  $('phase-filter').value = '';
  $('outcome-filter').value = '';
  if (updateURL) {
    const url = new URL(location.href);
    if (key !== null) url.searchParams.set('campaign', key);
    else url.searchParams.delete('campaign');
    history.replaceState(null, '', url);
  }
  if (key === null) {
    state.loading = false;
    render();
    return;
  }
  state.loading = true;
  $('title').textContent = 'Loading campaign…';
  try {
    const detail = await api('/api/research', {
      campaign: key
    });
    if (generation !== state.generation) return;
    state.detail = detail;
    state.loading = false;
    render();
  } catch (e) {
    if (generation !== state.generation) return;
    state.errors.push({
      campaign: key,
      error: e.message
    });
    state.loading = false;
    state.unavailableCampaign = key;
    render();
  }
}
async function refresh(initial = false) {
  $('refresh').disabled = true;
  try {
    const [research, runs] = await Promise.allSettled([api('/api/research'), api('/api/runs')]);
    state.errors = [];
    if (research.status === 'fulfilled') {
      state.campaigns = array(research.value.campaigns);
      state.root = research.value.root || state.root;
      state.errors.push(...array(research.value.errors));
      if (research.value.truncated) state.errors.push('Campaign discovery reached its display limit. Some records may not be shown.');
    } else state.errors.push(`Campaign records: ${research.reason.message}`);
    if (runs.status === 'fulfilled') {
      state.runs = array(runs.value.runs);
      state.root ||= runs.value.root;
      state.errors.push(...array(runs.value.errors));
    } else state.errors.push(`Experiment records: ${runs.reason.message}`);
    if (research.status === 'rejected' && runs.status === 'rejected') throw new Error('The local workspace could not be reached.');
    $('connection').textContent = 'Records synced';
    $('connection').className = 'connection connected';
    $('last-updated').textContent = `Synced · ${new Date().toLocaleTimeString('en-US', { hour12: false })}`;
    if (initial) {
      state.loading = false;
      const target = requestedCampaign || state.campaigns[0]?.key || null;
      requestedCampaign = null;
      await selectCampaign(target);
    } else if (state.campaign !== null) {
      const key = state.campaign,
        generation = state.generation;
      const detail = await api('/api/research', {
        campaign: key
      });
      if (generation === state.generation && key === state.campaign) {
        state.detail = detail;
        state.unavailableCampaign = null;
        render();
      }
    } else {
      state.loading = false;
      render();
    }
  } catch (error) {
    state.loading = false;
    $('connection').textContent = 'Connection interrupted';
    $('connection').className = 'connection failed';
    state.errors.push(error.message);
    renderErrors();
  } finally {
    $('refresh').disabled = false;
  }
}

$('trial-search').addEventListener('input', e => {
  state.search = e.target.value;
  renderTrials();
});
$('phase-filter').addEventListener('change', e => {
  state.phase = e.target.value;
  renderTrials();
  renderPhases();
});
$('outcome-filter').addEventListener('change', e => {
  state.outcome = e.target.value;
  renderTrials();
});
$('reset-filters').addEventListener('click', () => {
  state.phase = '';
  state.outcome = '';
  $('phase-filter').value = '';
  $('outcome-filter').value = '';
  renderTrials();
  renderPhases();
});
$('clear-method').addEventListener('click', () => {
  state.method = '';
  render();
});
$('mobile-method').addEventListener('change', e => {
  state.method = e.target.value;
  state.selected = null;
  render();
});
$('mobile-campaign').addEventListener('change', e => {
  const value = e.target.value;
  selectCampaign(value === 'runs:' ? null : value.slice('campaign:'.length));
});
$('refresh').addEventListener('click', () => refresh());
$('compare-nav').addEventListener('click', () => setTab('evaluation'));
$('view-all-knowledge').addEventListener('click', () => setTab('knowledge'));
$('view-all-evaluation').addEventListener('click', () => setTab('evaluation'));
for (const b of document.querySelectorAll('[data-tab]')) {
  b.addEventListener('click', () => setTab(b.dataset.tab));
  b.addEventListener('keydown', e => {
    const names = ['trials', 'knowledge', 'evaluation'],
      current = names.indexOf(state.tab);
    const index = e.key === 'ArrowRight' ? (current + 1) % 3 : e.key === 'ArrowLeft' ? (current + 2) % 3 : e.key === 'Home' ? 0 : e.key === 'End' ? 2 : -1;
    if (index >= 0) {
      e.preventDefault();
      setTab(names[index]);
      $(`tab-${names[index]}`).focus();
    }
  });
}
document.addEventListener('click', e => {
  if (!$('filters').contains(e.target)) $('filters').open = false;
});
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') $('filters').open = false;
});
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) refresh();
});
window.addEventListener('hashchange', () => {
  if (location.hash === '#compare') setTab('evaluation');
});
refresh(true);
setInterval(() => {
  if (!document.hidden && !$('refresh').disabled) refresh();
}, 15000);
