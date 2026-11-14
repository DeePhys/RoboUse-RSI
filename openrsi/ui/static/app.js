'use strict';
const $ = id => document.getElementById(id);
const categories = {
  llm: {
    name: 'LLM',
    sub: '完整交互 · 输入 / 输出 / 用量',
    icon: '✳'
  },
  policy: {
    name: 'Policy',
    sub: '底层策略 · 输入 / 预测动作',
    icon: '⌁'
  },
  benchmark: {
    name: 'Benchmark',
    sub: '仿真环境 · 观测 / 执行 / 评分',
    icon: '◇'
  },
  runtime: {
    name: 'Runtime',
    sub: '流程调度 · 记忆 / 检测 / 控制权',
    icon: '⇄'
  },
};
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
  more: false
};
const statusLabels = {
  running: '运行中',
  completed: '已结束',
  error: '运行出错',
  budget_exhausted: '预算耗尽',
  interrupted: '已中断',
  incomplete: '未完成',
  not_started: '尚未开始'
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
  latest: true
};
const roleNames = {
  operator: '规划',
  planner: '规划',
  screen: '筛查',
  judge: '判定',
  expert: '专家',
  vla: 'VLA',
  policy: '策略',
  environment: '环境',
  executor: '执行',
  primitives: '原语'
};
const typeLabels = {
  'call.started': '调用开始',
  'call.completed': '调用完成',
  'call.failed': '调用失败'
};

function node(tag, cls, text) {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (text !== undefined) el.textContent = text;
  return el;
}

function time(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleTimeString('zh-CN', {
    hour12: false
  });
}

function date(value) {
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString('zh-CN', {
    hour12: false
  });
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
  $('connection').textContent = ok ? (state.paused ? '界面更新已暂停 · 不影响实验' : '日志连接正常') : '连接中断 · 自动重试';
}

function notices() {
  const values = [state.listError, state.error].filter(Boolean);
  $('notice').hidden = !values.length;
  $('notice').textContent = values.join(' · ');
}
for (const [key, spec] of Object.entries(categories)) {
  state.events[key] = [];
  const panel = node('section', 'panel ' + key);
  panel.setAttribute('aria-label', spec.name + ' 日志');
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
  const query = $('run-search').value.toLowerCase();
  $('runs').replaceChildren();
  const runs = state.runs.filter(run => (run.key + ' ' + run.manifest.name).toLowerCase().includes(query));
  $('run-count').textContent = state.runs.length;
  for (const run of runs) {
    const b = node('button', 'run-item' + (run.key === state.key ? ' active' : ''));
    b.append(node('strong', '', run.manifest.name), node('small', '', date(run.manifest.created_at) + (run.manifest.experiment?.seed != null ? ` · seed ${run.manifest.experiment.seed}` : '')));
    const s = run.result?.execution?.status;
    b.append(node('span', 'run-state', (s === 'running' ? '● ' : '○ ') + (statusLabels[s] || '等待记录')));
    b.title = run.key;
    b.addEventListener('click', () => selectRun(run.key));
    $('runs').append(b);
  }
  if (!runs.length) $('runs').append(node('p', 'muted', query ? '没有匹配的实验。' : '此目录暂无新版实验记录。启动实验后会自动出现。'));
}
async function refreshRuns() {
  try {
    const data = await api('/api/runs');
    state.runs = data.runs;
    $('root').textContent = data.root;
    $('root').title = data.root;
    state.listError = data.errors.length ? `${data.errors.length} 个实验目录无法读取：${data.errors[0].error}` : '';
    drawRuns();
    notices();
    if (!state.key && state.runs.length) {
      const requested = new URLSearchParams(location.search).get('run');
      if (requested && !state.runs.some(r => r.key === requested)) {
        $('run-title').textContent = '等待指定实验';
        $('run-subtitle').textContent = requested + ' · 记录生成后自动显示';
      } else {
        selectRun(requested || state.runs[0].key);
      }
    }
    if (!state.key) connection(true);
  } catch (error) {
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
  viewState.latest = true;
  drawScene();
  state.generation++;
  state.cursor = '';
  state.lastSequence = -1;
  state.counts = {};
  state.more = false;
  for (const key of Object.keys(categories)) state.events[key] = [];
  state.error = '';
  $('last-event').textContent = '—';
  $('total').textContent = '0';
  $('role').replaceChildren(new Option('全部角色', ''));
  state.role = '';
  state.selected = null;
  $('detail-dialog').close();
  drawPanels();
  notices();
  clearTimeout(state.timer);
  state.timer = setTimeout(poll, 0);
}

function selectRun(key) {
  state.key = key;
  state.episode = '';
  $('episode').replaceChildren(new Option('全部轨迹', ''));
  state.search = '';
  $('event-search').value = '';
  resetStream();
  drawRuns();
  const run = state.runs.find(r => r.key === key);
  $('run-title').textContent = run ? run.manifest.name : key;
  $('run-subtitle').textContent = key;
  $('media-button').disabled = false;
  history.replaceState(null, '', '?' + new URLSearchParams({
    run: key
  }));
  $('execution').textContent = '读取中';
  $('verdict').textContent = '尚未评分';
  $('recording-status').textContent = '';
  $('recording-status').hidden = true;
}

function updateOverview(data) {
  const options = data.manifest.episodes || [];
  if (JSON.stringify([...$('episode').options].slice(1).map(o => o.value)) !== JSON.stringify(options)) {
    $('episode').replaceChildren(new Option('全部轨迹', ''), ...options.map((id, index) => new Option(`轨迹 ${index + 1}`, id)));
    $('episode').value = state.episode;
  }
  const result = state.episode ? data.episodes.find(e => e.episode_id === state.episode) || {} : data.result;
  const execution = result.execution?.status;
  $('execution').textContent = statusLabels[execution] || execution || '等待记录';
  $('execution').className = execution === 'error' ? 'negative' : execution === 'running' ? 'positive' : '';
  const success = result.task?.success;
  $('verdict').textContent = success === true ? (!state.episode && options.length > 1 ? '至少一条成功' : '成功') : success === false ? '未成功' : '尚未评分';
  $('verdict').className = success === true ? 'positive' : success === false ? 'negative' : '';
  $('run-subtitle').textContent = `${date(data.manifest.created_at)}${data.manifest.experiment?.seed != null ? ` · seed ${data.manifest.experiment.seed}` : ''} · ${options.length} 条轨迹`;
  $('run-title').title = state.key;
  const recording = data.manifest.recording || {};
  const storageErrors = [];
  if (recording.finalization_error) storageErrors.push(`训练数据生成失败，原始交互记录已保留：${recording.finalization_error}`);
  if (recording.media_export?.status === 'error') storageErrors.push(`视频预览生成失败：${recording.media_export.reason || '未记录原因'}`);
  $('recording-status').textContent = storageErrors.join('；');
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
    const data = await api('/api/events', params);
    const dialogues = await api('/api/llm', {
      run: state.key,
      ...(state.episode ? {
        episode: state.episode
      } : {}),
      ...(llmState.cursor ? {
        cursor: llmState.cursor
      } : {})
    });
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
      if (reset.category === 'benchmark')
        for (const [key, frame] of viewState.observations)
          if (frame.event.episode_id === reset.episode_id) viewState.observations.delete(key);
    }
    for (const [id, view] of Object.entries(data.presentations || {})) viewState.presentations.set(id, view);
    for (const event of data.events) {
      const view = getView(event);
      if (view.model && event.operation_id) viewState.models.set(event.operation_id, view.model);
      for (const observation of view.observations || (view.observation ? [view] : [])) {
        if (!observation.images?.length) continue;
        const identity = event.episode_id + ':' + observation.step;
        viewState.observations.set(identity, {
          identity,
          event,
          view: observation
        });
        if (viewState.observations.size > 500) viewState.observations.delete(viewState.observations.keys().next().value);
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
    const roles = [...new Set(Object.values(state.events).flat().map(e => e.role).filter(Boolean))].sort();
    for (const role of roles)
      if (![...$('role').options].some(o => o.value === role)) $('role').add(new Option(roleNames[role] || role, role));
    updateOverview(data);
    drawMethodState(data.method_state);
    if (data.events.length || data.resets.length || !dialogues.unchanged) {
      drawPanels();
      drawScene();
      drawCells();
    }
    const retained = new Set(Object.values(state.events).flatMap(events => events.flatMap(e => (e.policyCall?.sources || [e]).map(source => source.event_id))));
    for (const id of viewState.presentations.keys())
      if (!retained.has(id)) viewState.presentations.delete(id);
    if (viewState.models.size > 5000) viewState.models.delete(viewState.models.keys().next().value);
    state.error = dialogues.errors?.length ? `LLM 交互读取异常：${dialogues.errors[0]}` : data.errors.length ? `${data.errors.length} 条日志读取异常：${data.errors[0].stream} @ ${data.errors[0].offset}：${data.errors[0].error}` : '';
    notices();
    connection(true);
    $('sync-time').textContent = `${data.more ? '正在读取历史 · ' : '已同步 · '}${time(Date.now())}`;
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
  if (!usage) return '本次用量未提供';
  return [
    ['input_tokens', '输入'],
    ['output_tokens', '输出'],
    ['cached_input_tokens', '缓存命中']
  ].filter(([key]) => typeof usage[key] === 'number').map(([key, label]) => `${label} ${usage[key].toLocaleString()}`).join(' · ') + ' tokens';
}

function dialogueTitle(event) {
  const view = event.interaction;
  return Number.isInteger(view.turn) && view.turn > 0 ? `第 ${view.turn} 次调用 · ${view.title}` : view.title;
}

function dialoguePreview(value, input = false) {
  if (value === null || value === undefined) return input ? '未保存输入' : '等待模型返回';
  if (typeof value === 'string') return value.slice(0, 160);
  if (value.artifact_ref) return '已保存完整内容，点击查看';
  if (Array.isArray(value.public_events)) {
    const latest = [...value.public_events].reverse().find(e => e.item?.text || e.item?.command);
    const item = latest?.item;
    return item ? (item.text || item.command).slice(0, 160) : `已收到 ${value.public_events.length} 条会话事件`;
  }
  if (value.start) return '任务说明、可用工具与初始观测';
  if (Array.isArray(value.feedback)) return value.feedback.length ? `新增工具反馈 · ${value.feedback.length} 项，沿用此前会话` : '继续已有会话';
  if (value.kind === 'call') return '请求工具 · ' + (value.calls?.map(call => call.name || call.function?.name || '工具').join('、') || value.name || '工具');
  if (typeof value.text === 'string') return value.text.slice(0, 160);
  if (typeof value.content === 'string') return value.content.slice(0, 160);
  if (value.messages) return `${value.messages.length} 条有序消息`;
  return input ? '结构化输入，点击查看完整内容' : '结构化响应，点击查看完整内容';
}

function drawDialogues() {
  const box = $('llm-events'),
    scroll = box.scrollTop,
    rows = llmState.items.filter(matches);
  $('llm-count').textContent = `${llmState.truncated ? '当前窗口 · ' : ''}${rows.length} 次交互`;
  $('llm-count').title = `已读取 ${state.counts.llm || 0} 条底层事件`;
  const usage = $('llm-usage');
  usage.replaceChildren();
  for (const [index, session] of llmState.sessions.entries()) {
    if (!session.usage) continue;
    const text = (llmState.sessions.length > 1 ? `会话 ${index+1} 累计 · ` : '会话累计 · ') + tokenText(session.usage);
    usage.append(node('p', '', text));
  }
  if (llmState.sessions.some(s => s.usage)) usage.append(node('small', '', 'SDK 提供会话累计用量，不按工具决策分摊。'));
  if (llmState.truncated) {
    const notice = node('small', 'history-window-notice', '当前仅显示近期部分交互，较早交互未加载；首条不一定是第 1 次调用。');
    notice.title = '加载上限为 600 条底层事件或 8 MiB；调用轮次沿用原始记录。';
    usage.append(notice);
  }
  usage.hidden = !usage.childNodes.length;
  box.replaceChildren();
  if (!rows.length) box.append(node('div', 'empty', state.search || state.role ? '没有匹配的交互' : '等待模型交互'));
  for (const event of rows) {
    const view = event.interaction;
    const button = node('button', 'event dialogue' + (state.selected?.event_id === event.event_id ? ' selected' : ''));
    const top = node('div', 'event-top');
    top.append(node('time', '', time(event.timestamp)), node('span', 'event-name', dialogueTitle(event)), node('span', 'event-type' + (view.status === '失败' ? ' failed' : ''), view.status));
    button.append(top);
    for (const [label, value] of [
        ['模型输入', dialoguePreview(view.input, true)],
        ['模型输出', dialoguePreview(view.output)]
      ]) {
      const line = node('div', 'dialogue-preview');
      line.append(node('span', '', label), node('span', '', value));
      button.append(line);
    }
    const bottom = node('div', 'event-bottom');
    if (view.role) bottom.append(node('span', 'role-tag', view.role));
    if (Number.isInteger(view.step)) bottom.append(node('span', 'role-tag', `step ${view.step}`));
    bottom.append(node('span', 'event-preview', [view.model, view.native ? '用量见会话累计' : tokenText(view.usage)].filter(Boolean).join(' · ')));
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
  $('detail-category').textContent = 'LLM · 完整交互';
  $('detail-title').textContent = dialogueTitle(event);
  const meta = $('detail-meta');
  meta.replaceChildren();
  for (const [label, value] of [
      ['时间', date(event.timestamp)],
      ['轨迹', event.episode_id],
      ['控制步', view.step],
      ['角色', view.role],
      ['模型', view.model],
      ['状态', view.status],
      ['耗时', typeof view.duration_ms === 'number' ? (view.duration_ms / 1000).toFixed(2) + 's' : null],
      ['Token', view.native ? '会话级统计，无法准确归属到本轮' : tokenText(view.usage)]
    ])
    if (value != null) meta.append(node('dt', '', label), node('dd', '', value));
  const body = $('detail-body');
  body.replaceChildren();
  if (view.note) body.append(node('p', 'event-explanation', view.note));
  const outputLabel = view.output?.kind === 'call' || view.output?.type === 'function_call' || view.output?.type === 'tool_use' || view.output?.tool_calls?.length ? '模型输出：工具调用' : '模型输出';
  for (const [label, value] of [
      ['模型输入', view.input],
      [outputLabel, view.output]
    ]) {
    const section = node('section', 'dialogue-section');
    section.append(node('h3', '', label));
    section.append(value == null ? node('p', 'muted', label === '模型输入' ? '当前记录中没有保存输入。' : view.status === '等待响应' ? '正在等待模型响应，本条记录将在返回后更新。' : '未记录模型返回。') : renderLLMContent(value, run, label, label === '模型输入' ? {
      imageContext: view.input_image_context || []
    } : {}));
    body.append(section);
  }
  if (view.messages.length) {
    const section = node('section', 'dialogue-section');
    section.append(node('h3', '', '模型说明'), renderLLMContent(view.messages, run, '模型说明'));
    body.append(section);
  }
  if (view.feedback.length) {
    const section = node('section', 'dialogue-section');
    section.append(node('h3', '', '工具返回：执行结果'), node('p', 'muted', '这里显示工具执行后返回的数据；上方的模型输出是发起调用的请求。'), renderLLMContent(view.feedback, run, '工具返回'));
    body.append(section);
  }
  if (view.error) body.append(node('p', 'negative', view.error));
  const session = llmState.sessions.find(s => s.session_id === view.session && s.episode_id === event.episode_id);
  if (session?.usage) body.append(node('p', 'session-total', '会话累计 · ' + tokenText(session.usage)));
  $('developer-details').open = false;
  $('developer-body').replaceChildren(renderValue({
    interaction_events: view.sources,
    session_events: session?.events || []
  }, '原始事件', run, 3, true));
  $('related').disabled = !event.operation_id;
  $('copy-event').textContent = '复制关联事件 JSON';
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
    status: typeLabels[event.event] || '记录',
    images: []
  };
  return {
    ...view,
    role: view.role || roleNames[event.role] || event.role,
    model: view.model || viewState.models.get(event.operation_id)
  };
}
const cameraNames = {
  overview: '头部相机',
  cam_head: '头部相机',
  left_hand: '左腕相机',
  cam_left_wrist: '左腕相机',
  right_hand: '右腕相机',
  cam_right_wrist: '右腕相机',
  montage: '多相机拼图'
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

function imageTile(item, run) {
  const figure = node('figure', 'image-tile'),
    button = node('button', 'image-open'),
    image = node('img');
  const label = cameraNames[item.label] || item.label || '观测图像';
  image.src = imageURL(item, run);
  image.alt = label;
  image.loading = 'lazy';
  button.setAttribute('aria-label', '放大 ' + label);
  const error = node('span', 'image-load-error', '图像不可用');
  error.hidden = true;
  image.addEventListener('error', () => {
    error.hidden = false;
    image.hidden = true;
  });
  button.append(image, error);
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

function drawScene() {
  const frames = [...viewState.observations.values()].sort((a, b) => a.event.sequence - b.event.sequence);
  const chooser = $('frame-select');
  if (!frames.length) {
    chooser.replaceChildren(new Option('暂无观测', ''));
    $('scene-step').textContent = '等待图像';
    $('scene-images').replaceChildren(node('p', 'muted', '本次实验的相机画面会显示在这里。'));
    $('scene-images').dataset.frame = '';
    $('scene-note').textContent = '收到记录中的观测后自动显示，可点击图片放大。';
    $('previous-frame').disabled = $('next-frame').disabled = true;
    return;
  }
  if (viewState.latest || !frames.some(f => f.identity === viewState.frame)) viewState.frame = frames.at(-1).identity;
  const index = frames.findIndex(f => f.identity === viewState.frame),
    selected = frames[index];
  const episodeIds = [...new Set(frames.map(f => f.event.episode_id))];
  chooser.replaceChildren(...frames.map(f => new Option((episodeIds.length > 1 ? `轨迹 ${episodeIds.indexOf(f.event.episode_id)+1} · ` : '') + `第 ${f.view.step} 步`, f.identity)));
  chooser.value = selected.identity;
  $('scene-step').textContent = `第 ${selected.view.step} 步`;
  $('scene-note').textContent = `${viewState.latest ? '跟随最新记录' : '正在回看历史观测'} · ${time(selected.event.timestamp)} · 点击图片放大`;
  $('latest-frame').setAttribute('aria-pressed', String(viewState.latest));
  $('previous-frame').disabled = index === 0;
  $('next-frame').disabled = index === frames.length - 1;
  const signature = state.key + ':' + selected.identity + ':' + selected.event.event_id;
  if ($('scene-images').dataset.frame !== signature) {
    $('scene-images').replaceChildren(...selected.view.images.map(image => imageTile(image, state.key)));
    $('scene-images').dataset.frame = signature;
  }
}
$('frame-select').addEventListener('change', () => {
  viewState.frame = $('frame-select').value;
  viewState.latest = false;
  drawScene();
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
  viewState.latest = true;
  drawScene();
});

function matches(event) {
  if (state.role && event.role !== state.role) return false;
  if (!state.search) return true;
  return (JSON.stringify(event) + JSON.stringify(getView(event))).toLowerCase().includes(state.search.toLowerCase());
}

function drawPanels() {
  for (const key of Object.keys(categories)) {
    if (key === 'llm') {
      drawDialogues();
      continue;
    }
    const box = $(key + '-events'),
      scroll = box.scrollTop;
    const rows = state.events[key].filter(matches);
    $(key + '-count').textContent = key === 'policy' ? `${rows.length} 次交互` : (state.search || state.role ? `${rows.length} / ` : '') + (state.counts[key] || 0).toLocaleString();
    box.replaceChildren();
    if (!rows.length) {
      const finished = state.runs.find(r => r.key === state.key)?.result?.execution?.status === 'completed';
      const empty = node('div', 'empty');
      empty.append(node('strong', '', state.search || state.role ? '没有匹配的事件' : finished && key === 'policy' ? '本次未记录底层策略调用' : '等待 ' + categories[key].name + ' 日志'));
      empty.append(node('span', '', finished && key === 'policy' ? '直接 Python / 几何运动可在 Runtime 与 Benchmark 查看' : state.key ? '该类事件产生后会自动显示' : '选择实验，或启动一个使用新版记录格式的任务'));
      box.append(empty);
    }
    for (const event of rows) {
      const b = node('button', 'event' + (state.selected?.event_id === event.event_id ? ' selected' : ''));
      const top = node('div', 'event-top'),
        bottom = node('div', 'event-bottom');
      const view = getView(event);
      top.append(node('time', '', time(event.timestamp)), node('span', 'event-name', view.title));
      const type = node('span', 'event-type' + (view.status === '失败' ? ' failed' : ''), view.status);
      top.append(type);
      if (view.role) bottom.append(node('span', 'role-tag', view.role));
      const d = event.data || {};
      const brief = [view.model, view.step !== null && view.step !== undefined ? `第 ${view.step} 步` : '', view.summary].filter(Boolean).join(' · ');
      bottom.append(node('span', 'event-preview', brief));
      if (view.images?.length) bottom.append(node('span', 'image-badge', `${view.images.length} 张图`));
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
    label: '模型收到的图像',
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
      if (Object.keys(metadata).length) children.append(renderValue(metadata, '开发字段 · 调用标识', run, 3, true));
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
  const link = node('a', '', '下载附件');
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
    const button = node('button', 'secondary', '展开完整内容');
    button.addEventListener('click', async () => {
      button.disabled = true;
      button.textContent = '读取中…';
      try {
        const response = await fetch(url, {
          signal: AbortSignal.timeout(15000)
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        if (Number(response.headers.get('Content-Length')) > 4 * 1024 * 1024) throw new Error('附件超过 4 MiB，请下载查看');
        const bytes = await response.arrayBuffer();
        if (ref.sha256 && window.crypto?.subtle) {
          const digest = await crypto.subtle.digest('SHA-256', bytes);
          const hex = [...new Uint8Array(digest)].map(x => x.toString(16).padStart(2, '0')).join('');
          if (hex !== ref.sha256) throw new Error('附件校验失败');
        }
        const text = new TextDecoder().decode(bytes);
        box.append(renderValue(ref.encoding === 'json' || ref.artifact_ref.endsWith('.json') ? JSON.parse(text) : text, '内容', run));
        button.remove();
      } catch (error) {
        button.textContent = error.message;
        button.disabled = false;
      }
    });
    box.append(button);
    if ((label === '输入' || label === '输出') && ref.encoding === 'json') queueMicrotask(() => button.click());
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
      ['时间', date(event.timestamp)],
      ['角色', view.role || '未指定'],
      ['状态', view.status],
      ['模型', view.model],
      ['控制步', view.step]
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
    label: '交互内容'
  }) : renderValue(view.content, '交互内容', run));
  const data = event.data || {};
  if (event.category === 'policy') {
    const operation = data.operation || '';
    body.append(Object.hasOwn(data, 'input_ref') ? renderPolicyContent(data.input_ref, run, {
      label: '策略输入',
      operation
    }) : node('p', 'muted', '当前记录窗口中没有保存策略输入。'));
    body.append(Object.hasOwn(data, 'output_ref') ? renderPolicyContent(data.output_ref, run, {
      label: '策略输出',
      operation,
      actions: ['predict_actions', 'predict_action', 'get_action'].includes(operation)
    }) : node('p', 'muted', event.event === 'call.started' ? '策略正在执行，返回后会自动显示输出。' : event.event === 'call.failed' ? '调用失败，未返回策略输出。' : '当前记录窗口中没有保存策略输出。'));
    if (event.event === 'call.failed') body.append(renderPolicyContent({
      error_type: data.error_type,
      error: data.error
    }, run, {
      label: '调用失败',
      operation
    }));
  } else {
    if (Object.hasOwn(data, 'input_ref')) body.append(renderValue(data.input_ref, '输入', run));
    if (Object.hasOwn(data, 'output_ref')) body.append(renderValue(data.output_ref, '输出', run));
  }
  if (!Object.hasOwn(data, 'input_ref') && !Object.hasOwn(data, 'output_ref') && view.content == null && event.event !== 'call.failed') {
    const technical = new Set(['session_id', 'service_id', 'request_id', 'operation_id', 'parent_operation_id', 'model', 'adapter', 'settings', 'options', 'visibility', 'method', 'kind', 'payload', 'source']);
    const publicData = Object.fromEntries(Object.entries(data).filter(([key]) => !technical.has(key)));
    if (Object.keys(publicData).length) body.append(event.category === 'policy' ? renderPolicyContent(publicData, run, {
      label: '记录内容'
    }) : renderValue(publicData, '记录内容', run));
  }
  $('developer-details').open = false;
  $('developer-body').replaceChildren(renderValue(event.policyCall?.sources || event, '完整原始事件', run, 3, true));
  $('related').disabled = !event.operation_id;
  $('copy-event').textContent = '复制原始 JSON';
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
  drawPanels();
});
$('copy-event').addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(JSON.stringify(state.selected.interaction?.sources || state.selected.policyCall?.sources || state.selected, null, 2));
    $('copy-event').textContent = '已复制';
  } catch {
    $('copy-event').textContent = '复制失败，请选中文本复制';
  }
});
$('run-search').addEventListener('input', drawRuns);
$('event-search').addEventListener('input', () => {
  state.search = $('event-search').value;
  drawPanels();
});
$('role').addEventListener('change', () => {
  state.role = $('role').value;
  drawPanels();
});
$('episode').addEventListener('change', () => {
  state.episode = $('episode').value;
  resetStream();
});
$('follow').addEventListener('change', drawPanels);
$('reload').addEventListener('click', resetStream);
$('pause').addEventListener('click', () => {
  state.paused = !state.paused;
  $('pause').textContent = state.paused ? '恢复更新' : '暂停更新';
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
  $('media-body').replaceChildren(node('p', 'muted', '正在读取视频列表…'));
  $('media-dialog').showModal();
  try {
    const data = await api('/api/media', {
      run
    });
    $('media-body').replaceChildren();
    const files = cell ? data.files.filter(file => file.episode === cell.episode) : data.files;
    if (!files.length) $('media-body').append(node('p', 'muted', '暂时没有本轨迹已保存的视频。实验录制结束后可重新打开此窗口。'));
    for (const file of files) {
      const card = node('div', 'media-card'),
        video = node('video');
      video.controls = true;
      video.preload = 'metadata';
      video.src = fileURL(run, file.path);
      card.append(node('p', '', file.cameras?.length ? `${file.episode} · ${file.cameras.map(camera => cameraNames[camera] || camera).join(' / ')} · 同步回放` : file.path));
      let clip = null;
      if (cell && file.frame_map) {
        try {
          const response = await fetch(fileURL(run, file.frame_map));
          if (response.ok) clip = cellMediaWindow(await response.json(), cell.before, cell.after);
        } catch {
          /* Keep full video accessible when mapping is unavailable. */
        }
      }
      if (cell) card.append(node('p', 'muted', clip ? `Cell ${cell.number} · 原生步 ${cell.before} → ${cell.after} · 按记录帧定位，视频时间不代表模型思考耗时` : '缺少可验证的帧映射，显示整段视频。'));
      const controls = node('div', 'cell-actions'),
        rate = node('select');
      rate.setAttribute('aria-label', '视频播放速度');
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
        const play = node('button', 'secondary', '播放本 cell 片段');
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
  $('cell-count').textContent = `${cells.length} 个已执行 cell`;
  $('cell-tabs').dataset.selected = cell.id;
  $('cell-tabs').replaceChildren();
  const episodes = [...new Set(cells.map(c => c.episode))];
  for (const entry of cells) {
    const title = (episodes.length > 1 ? `轨迹 ${episodes.indexOf(entry.episode)+1} · ` : '') + `Cell ${entry.number} · ${entry.status}`;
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
  $('cell-output').textContent = [cell.stdout, cell.stderr, cell.value != null ? '末表达式：' + asText(cell.value) : null, cell.error ? asText(cell.error) : null].filter(v => v !== null && v !== undefined && v !== '').join('\n') || '（没有显式文本输出）';
  $('cell-status').textContent = cell.status;
  $('cell-status').className = cell.status === '代码异常' ? 'negative' : '';
  const metrics = [cell.interaction ? `关联模型交互 · ${dialogueTitle(cell.interaction)}` : '当前窗口未匹配模型交互',
    cell.controls == null ? '控制步区间未记录' : `实际控制 ${cell.controls} 步`,
    cell.before != null ? `原生步数 ${cell.before} → ${cell.after}` : null,
    cell.llm_inside != null ? `cell 内新增规划请求 ${cell.llm_inside}` : null
  ];
  $('cell-meta').replaceChildren(...metrics.filter(Boolean).map(m => node('span', '', m)));
  $('cell-actions').replaceChildren();
  for (const [label, step] of [
      ['执行前画面', cell.before],
      ['执行后画面', cell.after]
    ]) {
    const key = cell.episode + ':' + step,
      button = node('button', 'secondary', label);
    button.disabled = step == null || !viewState.observations.has(key);
    button.addEventListener('click', () => {
      viewState.frame = key;
      viewState.latest = false;
      drawScene();
      $('scene').scrollIntoView({
        behavior: 'smooth',
        block: 'start'
      });
    });
    $('cell-actions').append(button);
  }
  if (cell.interaction) {
    const button = node('button', 'secondary', '查看完整模型交互');
    button.addEventListener('click', () => showDialogue(cell.interaction));
    $('cell-actions').append(button);
  }
  const movie = node('button', 'secondary', '回放本 cell 视频');
  movie.addEventListener('click', () => showMedia(cell));
  $('cell-actions').append(movie);
  const evidence = node('button', 'secondary', '查看原始执行事件');
  evidence.addEventListener('click', () => showEvent(cell.event));
  $('cell-actions').append(evidence);
  $('cell-call-body').replaceChildren();
  if (!Array.isArray(cell.calls)) $('cell-call-body').append(node('p', 'muted', '这份旧记录未单独保存原语明细；不能把代码中的调用当作实际执行次数。'));
  else {
    if (!cell.calls.length) $('cell-call-body').append(node('p', 'muted', '本 cell 未调用机器人 API。'));
    const list = node('ol', 'cell-call-list');
    for (const call of cell.calls) {
      const item = node('li');
      item.append(node('strong', '', call.name || call.tool || '调用'));
      item.append(node('pre', '', JSON.stringify(call.args ?? call.kwargs ?? {}, null, 2)));
      if (call.t != null) item.append(node('span', 'muted', `cell 开始后 ${call.t}s · `));
      if (call.s != null || call.elapsed_s != null) item.append(node('span', 'muted', `耗时 ${call.s ?? call.elapsed_s}s`));
      if (call.ok != null) item.append(node('span', 'muted', call.ok ? ' · 正常返回' : ' · 调用异常'));
      if (call.error) item.append(node('pre', '', asText(call.error)));
      if (call.summary) item.append(node('pre', '', asText(call.summary)));
      list.append(item);
    }
    $('cell-call-body').append(list);
  }
  $('cell-calls').open = cell.image_kind === 'requested';
  const imageLabel = cell.image_kind === 'requested' ? '本 cell 请求的图片（模型窗口另见完整交互）' : '本 cell 显式返回模型的图片';
  const imageCount = cell.image_count ?? cell.images.length;
  $('cell-image-note').textContent = cell.images_known ? `${imageLabel}：${imageCount} 张${imageCount!==cell.images.length ? `（下方预览 ${cell.images.length} 张，原始记录保留全部引用）`:''}` : '旧记录未按 cell 关联 look 图片；下一轮模型输入可查到保留图像，不能据此认定本 cell 返回 0 张。';
  $('cell-images').replaceChildren(...cell.images.map((img, index) => imageTile({
    ...img,
    label: `${cell.image_kind==='requested'?'请求':'反馈'}图片 ${index+1}`
  }, state.key)));
  $('cell-note').textContent = [cell.link, cell.restarted ? 'Python worker 曾重启，状态可能丢失。' : null,
    '控制步取自环境执行记录，不等同于原语调用次数。相机原始帧与模型收到的图片分别展示。'
  ].filter(Boolean).join(' · ');
}

drawPanels();
refreshRuns();
setInterval(refreshRuns, 5000);
