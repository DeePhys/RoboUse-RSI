'use strict';

// Reading projections only: preserve recorded payloads and never manufacture a
// request by matching a neighbouring event or by interpreting model prose.
(function(root) {
  const roleIds = ['orchestration', 'context', 'execution', 'evaluation', 'learning'];
  const callEvents = new Set(['call.started', 'call.completed', 'call.failed']);
  // PolicyRecording retains these historical names without a "context." prefix.
  const contextRecords = new Set(['context_window', 'image_budget',
    'head_calibration_context', 'train_reference_checks'
  ]);
  const executionOperations = new Set(['python', 'python.execute', 'shell.command',
    'intervention.execute', 'execute', 'execute_plan', 'execute_motion', 'move_to',
    'set_gripper', 'stabilize', 'place_in_bin', 'pi0_pick', 'policy.run', 'segment',
    'back_project', 'view_env_state', 'execution_trace', 'action_schema', 'observe',
    'read_text_file', 'write_text_file', 'list_dir'
  ]);
  const protocol = new Set(['event', 'time', 'operation', 'event_id', 'run_id',
    'episode_id', 'operation_id', 'parent_operation_id', 'session_id', 'request_id',
    'thread_id', 'turn_id', 'client_id', 'service_id'
  ]);
  const titles = {
    'agent.decide': 'Plan next action',
    'episode.started': 'Start trajectory',
    'method.configured': 'Configure workflow',
    'method.profile': 'Record task tools and prompts',
    'method.finished': 'Finish workflow',
    'method.failed': 'Workflow failed',
    'capabilities.registered': 'Register available tools',
    'policy_window': 'Schedule policy execution window',
    'intervention.requested': 'Request intervention',
    'intervention.execute': 'Execute intervention plan',
    'repair_budget_exhausted': 'Intervention budget exhausted',
    'plan.updated': 'Update task and recovery plan',
    'plan.created': 'Create task plan',
    'plan.revised': 'Revise task plan',
    'emerge.updated': 'Update verified plan',
    'memory.selected': 'Select context memory',
    'memory.appended': 'Append execution memory',
    'memory.finalized': 'Save execution memory',
    'memory.images_trimmed': 'Trim model image context',
    'context.compacted': 'Compact working context',
    'context_window': 'Record model context window',
    'image_budget': 'Record context image budget',
    'head_calibration_context': 'Record camera calibration context',
    'train_reference_checks': 'Check demonstration references',
    'experience.snapshot': 'Read experience snapshot',
    'memory.inspect': 'Inspect execution memory',
    'memory.read': 'Read archived memory',
    'context.read': 'Read working context',
    'context.replace': 'Replace working context',
    'knowledge.read': 'Read skills and lessons',
    'knowledge.write': 'Save skills and lessons',
    'knowledge.freeze': 'Freeze transferable knowledge',
    'code_policy.cell': 'Execute Python cell',
    'code_policy.primitives': 'Record cell primitive calls',
    'code_dialogue.tool': 'Receive Python execution feedback',
    'tool_results': 'Receive tool execution feedback',
    'python': 'Execute Python cell',
    'python.execute': 'Execute Python control code',
    'shell.command': 'Execute robot shell command',
    'robot.execute_chunk': 'Execute robot action chunk',
    'execute': 'Execute robot action',
    'execute_plan': 'Execute intervention plan',
    'execute_motion': 'Execute planned motion',
    'repair': 'Receive intervention feedback',
    'screen': 'Screen execution risk',
    'judgment': 'Judge intervention need',
    'judge': 'Judge intervention need',
    'verification': 'Verify intervention',
    'terminal_screen': 'Screen terminal state',
    'verification_unavailable': 'Verification unavailable',
    'benchmark.scored': 'Record benchmark score',
    'result.normalized': 'Record experiment outcome',
    'result': 'Read task outcome',
    'episode_done': 'Check episode status',
    'usage.reported': 'Record model usage',
    'reflection': 'Distill experience drafts',
    'distillation.completed': 'Complete experience distillation',
    'experience.distilled': 'Distill experience',
    'publication': 'Publish skills and lessons',
    'knowledge.written': 'Save knowledge revision',
    'knowledge.published': 'Publish knowledge',
    'knowledge.frozen': 'Freeze knowledge snapshot',
    'knowledge.revised': 'Revise knowledge',
    'knowledge.validated': 'Validate knowledge',
    'plan.published': 'Publish reusable plan',
    'grounded_plan.created': 'Create grounded reusable plan',
    'exploration.finished': 'Finish exploration'
  };
  const own = (value, key) => value != null && Object.prototype.hasOwnProperty.call(value, key);
  const object = value => value && typeof value === 'object' && !Array.isArray(value);
  const number = value => Number.isFinite(value) ? value : 0;
  const bySequence = (a, b) => number(a.sequence) - number(b.sequence);
  const keyOf = (event, runKey) => JSON.stringify([
    event.run_id || runKey || '', event.episode_id || '', event.operation_id
  ]);
  const sourceKey = (event, runKey) => JSON.stringify([
    event.run_id || runKey || '', event.episode_id || '', event.event_id
  ]);
  const label = value => titles[value] || String(value || 'Recorded interaction')
    .replace(/[._]/g, ' ').replace(/^./, c => c.toUpperCase());
  const failure = data => own(data, 'error_type') && own(data, 'error') ? {
    error_type: data.error_type,
    error: data.error
  } : data.error || data.error_type;

  function classify(event) {
    const kind = event.event || '',
      data = event.data || {},
      op = data.operation || '';
    if (event.category === 'policy' || event.category === 'llm') return null;
    if (event.category === 'runtime' && contextRecords.has(kind)) return 'context';
    if (/^knowledge\.(write|freeze)$/.test(op)) return 'learning';
    if (/^(memory|context)\./.test(op) || op === 'knowledge.read') return 'context';
    if (op === 'agent.decide' || /^plan\./.test(op)) return 'orchestration';
    if (['screen', 'judge', 'verification', 'result', 'episode_done'].includes(op) ||
      /^(evaluation|verification|diagnosis)\./.test(op)) return 'evaluation';
    if (callEvents.has(kind)) {
      if (event.category === 'benchmark' && ['observe', 'get_observation'].includes(op)) return null;
      return op && (event.category === 'benchmark' || executionOperations.has(op) ||
        /^(robot|motion|robot_cells)\./.test(op)) ? 'execution' : null;
    }
    if (['reflection', 'publication', 'distillation.completed', 'experience.distilled',
        'knowledge.written', 'knowledge.published', 'knowledge.frozen', 'knowledge.revised',
        'knowledge.validated', 'plan.published', 'grounded_plan.created'
      ].includes(kind)) return 'learning';
    if (/^(memory|context)\./.test(kind) || kind === 'experience.snapshot' ||
      kind === 'knowledge.read') return 'context';
    if (['screen', 'judgment', 'verification', 'terminal_screen', 'verification_unavailable',
        'benchmark.scored', 'result.normalized', 'usage.reported'
      ].includes(kind) ||
      /^(verification|diagnosis|evaluation)\./.test(kind)) return 'evaluation';
    if (['policy_window', 'intervention.requested', 'repair_budget_exhausted', 'episode.started',
        'method.configured', 'method.profile', 'method.finished', 'method.failed',
        'capabilities.registered', 'emerge.updated', 'exploration.finished'
      ].includes(kind) ||
      /^plan\./.test(kind)) return 'orchestration';
    if (['code_policy.cell', 'code_policy.primitives', 'code_dialogue.tool', 'tool_results',
        'repair', 'control_step.executed'
      ].includes(kind) ||
      /^(motion|robot_cells)\./.test(kind)) return 'execution';
    return null;
  }

  function dialogueRole(event) {
    // A service implementation is not a functional role: generic executor/VLA
    // calls remain exclusively in the existing LLM/Policy streams.
    const role = String(event.role || event.interaction?.role || '').toLowerCase();
    if (['screen', 'screener', 'judge', 'judgment', 'expert', 'verifier', 'verification',
        'evaluation'
      ].includes(role)) return 'evaluation';
    if (['planner', 'planning', 'operator', 'supervisor'].includes(role)) return 'orchestration';
    if (['memory', 'context', 'retriever'].includes(role)) return 'context';
    if (['reflection', 'reflector', 'distiller', 'learning'].includes(role)) return 'learning';
    return null;
  }

  function recordPayload(data) {
    return Object.fromEntries(Object.entries(data).filter(([key]) => !protocol.has(key)));
  }

  function recordIO(event) {
    const data = event.data || {};
    let input = own(data, 'input_ref') ? data.input_ref : undefined;
    let output = own(data, 'output_ref') ? data.output_ref : undefined;
    if (contextRecords.has(event.event) && own(data, 'record')) {
      // This is the saved context result, not an inferred context-builder input.
      if (output === undefined) output = data.record;
    } else if (event.event === 'memory.selected') {
      input = own(data, 'observation') ? data.observation : input;
      output = own(data, 'selection') ? data.selection : output;
    } else if (event.event === 'memory.appended') {
      input = own(data, 'interaction') ? data.interaction : input;
      output = own(data, 'unit') ? data.unit : output;
    } else if (event.event === 'code_policy.cell') {
      input = own(data, 'code') ? data.code : input;
      const feedback = {};
      for (const key of ['output', 'stdout', 'stderr', 'value', 'error', 'stopped', 'restarted',
          'requested_images', 'step_before', 'step_after'
        ])
        if (own(data, key)) feedback[key] = data[key];
      if (Object.keys(feedback).length) output = feedback;
    } else if (event.event === 'tool_results' && object(data.record) && !data.record.artifact_ref) {
      input = own(data.record, 'input') ? data.record.input : input;
      output = own(data.record, 'output') ? data.record.output : output;
    }
    // These are record-only results, not reconstructed upstream requests.
    if (output === undefined && !own(data, 'output_ref') && !callEvents.has(event.event))
      output = recordPayload(data);
    return {
      input,
      output
    };
  }

  function projectRoleCalls({
    events = {},
    dialogues = [],
    llmitems,
    runKey = '',
    limit = 200
  } = {}) {
    const result = Object.fromEntries(roleIds.map(role => [role, []]));
    const raw = Object.values(events).flatMap(rows => Array.isArray(rows) ? rows : [])
      .flatMap(event => event.policyCall?.sources || event.roleCall?.sources || [event]);
    const latest = new Map();
    for (const event of raw) {
      if (!object(event)) continue;
      const key = event.event_id ? sourceKey(event, runKey) : event;
      latest.set(key, event);
    }
    const unique = [...latest.values()];
    unique.sort(bySequence);
    const groups = new Map();
    for (const event of unique) {
      const roleId = classify(event);
      if (!roleId) continue;
      if (callEvents.has(event.event) && event.operation_id) {
        // Category remains a secondary discriminator so a malformed reused ID
        // never combines a benchmark receipt with an unrelated runtime call.
        const key = JSON.stringify([keyOf(event, runKey), event.category]);
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(event);
        continue;
      }
      const data = event.data || {},
        io = recordIO(event);
      const failed = event.event.endsWith('.failed') || own(data, 'error_type');
      result[roleId].push({
        id: 'record:' + sourceKey(event, runKey),
        roleId,
        title: label(data.operation || event.event) + (event.event === 'context_window' &&
          Number.isInteger(data.record?.turn) && data.record.turn > 0 ? ` · Call ${data.record.turn}` : ''),
        status: failed ? 'Failed' : event.event === 'call.started' ? 'Running' : event.event === 'call.completed' ? 'Returned' : 'Recorded',
        timestamp: event.timestamp,
        episode_id: event.episode_id,
        sequence: event.sequence,
        input: io.input,
        output: event.event === 'call.failed' ? undefined : io.output,
        error: failure(data),
        duration_ms: data.duration_ms,
        event,
        sources: [event],
        sourceLabel: event.category === 'benchmark' ? 'Benchmark receipt' : 'Runtime record'
      });
    }
    for (const sources of groups.values()) {
      const first = sources[0],
        last = sources[sources.length - 1];
      const data = Object.assign({}, ...sources.map(event => event.data || {}));
      const roleId = classify({
        ...first,
        data
      });
      if (!roleId) continue;
      const failed = last.event === 'call.failed';
      const merged = {
        ...first,
        event: last.event,
        sequence: last.sequence,
        data
      };
      result[roleId].push({
        id: 'call:' + keyOf(first, runKey) + ':' + first.category,
        roleId,
        title: label(data.operation),
        status: failed ? 'Failed' : last.event === 'call.completed' ? 'Returned' : 'Running',
        timestamp: first.timestamp,
        episode_id: first.episode_id,
        sequence: last.sequence,
        input: own(data, 'input_ref') ? data.input_ref : undefined,
        output: failed ? undefined : own(data, 'output_ref') ? data.output_ref : undefined,
        error: failed ? failure(data) || 'Call failed' : undefined,
        duration_ms: data.duration_ms,
        event: merged,
        sources,
        sourceLabel: first.category === 'benchmark' ? 'Benchmark call' : 'Runtime call'
      });
    }
    const modelRows = Array.isArray(llmitems) ? llmitems : dialogues;
    const latestModels = new Map();
    for (const event of modelRows || []) {
      if (object(event)) latestModels.set(sourceKey(event, runKey), event);
    }
    for (const event of latestModels.values()) {
      if (!object(event) || !object(event.interaction)) continue;
      const roleId = dialogueRole(event);
      if (!roleId) continue;
      const key = sourceKey(event, runKey);
      const view = event.interaction;
      const sources = Array.isArray(view.sources) ? view.sources : [event];
      const failed = view.status === 'Failed' || !!view.error;
      result[roleId].push({
        id: 'model:' + key,
        roleId,
        title: view.title || label(event.role),
        status: failed ? 'Failed' : ['Awaiting response', 'Pending', 'Running'].includes(view.status) ?
          'Running' : view.status || 'Recorded',
        timestamp: event.timestamp,
        episode_id: event.episode_id,
        sequence: Math.max(number(event.sequence), ...sources.map(source => number(source.sequence))),
        input: own(view, 'input') ? view.input : undefined,
        output: failed ? undefined : own(view, 'output') ? view.output : undefined,
        error: view.error,
        duration_ms: view.duration_ms,
        event,
        sources,
        sourceLabel: 'LLM interaction'
      });
    }
    for (const roleId of roleIds) result[roleId] = limit > 0 ? result[roleId].sort(bySequence).slice(-limit) : [];
    return result;
  }

  const api = {
    projectRoleCalls
  };
  root.RoboUseRoleStreams = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(globalThis);
