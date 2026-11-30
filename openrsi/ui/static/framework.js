'use strict';

// Framework stages are projected from saved evidence. The ordered trail is a
// chronology, not a claim that adjacent records have a causal relationship.
(function(root) {
  const definitions = [
    ['orchestration', 'Agent', 'Plan · Decide'],
    ['execution', 'Execution', 'Act · Observe'],
    ['evaluation', 'Evaluation', 'Verify · Assess'],
    ['context', 'Context', 'Memory · Skill'],
    ['learning', 'Learning', 'Update · Refine'],
  ];
  const array = value => Array.isArray(value) ? value : [];
  const own = (value, key) => value != null && Object.prototype.hasOwnProperty.call(value, key);
  const identity = event => JSON.stringify([event.run_id, event.episode_id, event.operation_id || event.event_id]);
  const actionTools = new Set(['act', 'python', 'python.execute', 'execute', 'execute_plan',
    'execute_motion', 'move_to', 'set_gripper', 'robot.execute_chunk'
  ]);
  const toolName = tool => tool?.function?.name || tool?.name;

  function isActionDecision(event) {
    const view = event.interaction;
    if (!view) return false;
    const role = String(event.role || view.role || '').toLowerCase();
    // Evaluation, memory and learning models keep their functional role even
    // when their context includes robot tools or previous action proposals.
    if (!['', 'generic', 'planner', 'planning', 'operator', 'supervisor', 'executor', 'execution', 'vla', 'policy'].includes(role)) return false;
    if (['executor', 'execution', 'vla', 'policy'].includes(role)) return true;
    const inputs = [view.input, view.adapter_input,
      ...array(view.sources).filter(source => source.category === 'llm' &&
        source.operation_id === event.operation_id && source.event === 'call.started').map(source => source.data?.input_ref)
    ];
    const actionContract = inputs.some(input => {
      if (!input || typeof input !== 'object') return false;
      if (actionTools.has(toolName(input.tool_choice))) return true;
      const tools = array(input.tools);
      return tools.length > 0 && tools.every(tool => actionTools.has(toolName(tool)));
    });
    const output = view.output;
    const calls = [
      ...array(output?.output).filter(item => item.type === 'function_call'),
      ...array(output?.tool_calls),
      ...array(output?.choices).flatMap(choice => array(choice.message?.tool_calls)),
      ...(output?.kind === 'call' ? [output] : []),
    ];
    return actionContract || calls.some(call => actionTools.has(toolName(call)));
  }

  function isRobotReceipt(row) {
    const record = row.event?.data?.record;
    return row.event?.event === 'tool_results' && record &&
      Number.isFinite(record.executed_steps) && Array.isArray(record.executed_step_interval);
  }

  function recordedCalls(events, category) {
    const rows = array(events).flatMap(event => event.policyCall?.sources || [event]);
    const unique = [...new Map(rows.map(event => [JSON.stringify([event.run_id, event.episode_id, event.event_id]), event])).values()];
    const groups = new Map();
    for (const event of unique.sort((a, b) => a.sequence - b.sequence)) {
      if (!['call.started', 'call.completed', 'call.failed'].includes(event.event)) continue;
      const key = identity(event);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(event);
    }
    return [...groups.entries()].map(([id, sources]) => {
      const first = sources[0],
        last = sources.at(-1);
      const data = Object.assign({}, ...sources.map(event => event.data || {}));
      const failed = last.event === 'call.failed';
      return {
        id: category + ':' + id,
        title: String(data.operation || 'Recorded call').replace(/[._]/g, ' '),
        status: failed ? 'Failed' : last.event === 'call.completed' ? 'Returned' : 'Running',
        timestamp: first.timestamp,
        episode_id: first.episode_id,
        sequence: last.sequence,
        input: data.input_ref,
        output: failed ? undefined : data.output_ref,
        error: failed ? [data.error_type, data.error].filter(Boolean).join(': ') || 'Call failed' : undefined,
        duration_ms: data.duration_ms,
        event: {
          ...first,
          event: last.event,
          data
        },
        sources,
        sourceLabel: category === 'policy' ? 'Policy call' : category === 'benchmark' ? 'Environment call' : 'Policy service call',
      };
    });
  }

  function modelHistory(events, dialogues, runKey) {
    const richer = array(dialogues).filter(event => event?.interaction);
    const operations = new Set(),
      sourceIds = new Set();
    const scoped = (event, value) => JSON.stringify([event.run_id ?? runKey, event.episode_id, value]);
    for (const event of richer) {
      for (const source of [event, ...array(event.interaction.sources).filter(source => source.category === 'llm')]) {
        if (source.operation_id != null) operations.add(scoped(source, source.operation_id));
        if (source.event_id != null) sourceIds.add(scoped(source, source.event_id));
      }
    }
    // The dialogue endpoint is a recent window. Earlier raw lifecycle records
    // still establish a model call, its functional role and its saved I/O.
    const fallback = recordedCalls(events, 'llm').filter(row =>
      !row.sources.some(source => (source.operation_id != null && operations.has(scoped(source, source.operation_id))) ||
        (source.event_id != null && sourceIds.has(scoped(source, source.event_id))))).map(row => ({
      ...row.event,
      role: row.event.role || row.sources.find(source => source.role)?.role,
      interaction: {
        title: 'Model interaction',
        status: row.status,
        input: row.input,
        output: row.output,
        error: row.error,
        duration_ms: row.duration_ms,
        sources: row.sources,
      },
    }));
    return [...fallback, ...richer];
  }

  function projectFramework({
    events = {},
    dialogues = [],
    runKey = '',
    limit = 200
  } = {}) {
    dialogues = modelHistory(events.llm, dialogues, runKey);
    const streams = root.RoboUseRoleStreams.projectRoleCalls({
      events,
      dialogues,
      runKey,
      limit
    });
    const robotReceipts = streams.execution.filter(isRobotReceipt);
    // Collect inference and simulator records separately before combining them
    // in Execution. Each source stays a distinct interaction and stage.
    streams.execution = streams.execution.filter(row => row.event.category !== 'benchmark' && !isRobotReceipt(row));
    // Policy inference is an implementation of this diagram's execution block.
    // The original LLM/Policy readers keep their own unmodified counts and rows.
    streams.execution.push(...recordedCalls(events.policy, 'policy'));
    const policyService = recordedCalls(events.runtime, 'runtime').filter(row =>
      row.event.role === 'policy' || row.event.data.service_id === 'policy');
    streams.execution.push(...policyService.filter(row => row.event.data.operation === 'predict_actions'));
    streams.orchestration.push(...policyService.filter(row => row.event.data.operation === 'get_action').map(row =>
      ({
        ...row,
        title: 'Request / receive policy actions',
        coordination: true,
        mappingNote: 'Policy service boundary: requests a decision and returns its action batch. Nested context preparation and model inference appear as their own recorded stages.'
      })));
    streams.context.push(...policyService.filter(row => ['update_obs', 'update_obs_batch'].includes(row.event.data.operation)).map(row =>
      ({
        ...row,
        title: 'Update policy observation',
        mappingNote: 'The policy receives an observation. This is separate from the simulator acquiring it.'
      })));
    streams.orchestration.push(...policyService.filter(row => ['reset', 'finalize'].includes(row.event.data.operation)).map(row =>
      ({
        ...row,
        title: row.event.data.operation === 'reset' ? 'Initialize policy session' : 'Finish policy session'
      })));
    const actionModels = new Set(dialogues.filter(isActionDecision));
    streams.orchestration = streams.orchestration.filter(row => !actionModels.has(row.event));
    for (const event of dialogues) {
      if (!actionModels.has(event)) continue;
      const view = event.interaction,
        failed = view.status === 'Failed' || !!view.error;
      const pending = ['Awaiting response', 'Pending', 'Running'].includes(view.status);
      streams.execution.push({
        id: 'execution-model:' + JSON.stringify([event.run_id || runKey, event.episode_id, event.event_id]),
        title: 'Generate actions / control code',
        status: failed ? 'Failed' : pending ? 'Running' : view.status,
        timestamp: event.timestamp,
        episode_id: event.episode_id,
        sequence: event.sequence,
        input: view.input,
        output: failed || (pending && view.output == null) ? undefined : view.output,
        error: view.error,
        duration_ms: view.duration_ms,
        event,
        sources: view.sources || [event],
        sourceLabel: 'LLM interaction',
        mappingNote: 'The model proposes robot actions or control code. Simulator execution and observations are separate stages within Execution.',
      });
    }
    const benchmarkCalls = recordedCalls(events.benchmark, 'benchmark');
    // A simulator's done flag is a lifecycle guard, not a success verdict or
    // a verifier invocation. Keep it with the environment work in Execution.
    streams.evaluation = streams.evaluation.filter(row => !(row.event.category === 'benchmark' && row.event.data?.operation === 'episode_done'));
    streams.environment = benchmarkCalls.filter(row =>
      !['result', 'score', 'get_score'].includes(row.event.data.operation)).map(row => row.event.data.operation === 'episode_done' ? {
      ...row,
      title: 'Check environment status',
      mappingNote: 'Checks whether the episode has ended; this is not a task success verdict.'
    } : row);
    streams.environment.push(...robotReceipts.map(row => ({
      ...row,
      title: 'Receive robot execution feedback',
      output: own(row.event.data, 'output_ref') ? row.output : own(row.event.data.record, 'output') ? row.event.data.record.output : row.event.data.record,
      sourceLabel: 'Environment execution receipt',
      mappingNote: 'Saved executed steps and simulator feedback; separate from the proposed actions.'
    })));
    streams.evaluation.push(...benchmarkCalls.filter(row => ['score', 'get_score'].includes(row.event.data.operation)));
    for (const event of array(events.benchmark)) {
      const data = event.data || {};
      if (event.event === 'result.received') {
        streams.evaluation.push({
          id: 'benchmark-result:' + JSON.stringify([event.run_id, event.episode_id, event.event_id]),
          title: 'Read benchmark result',
          status: 'Recorded',
          timestamp: event.timestamp,
          sequence: event.sequence,
          episode_id: event.episode_id,
          input: undefined,
          output: own(data, 'native_result') ? data.native_result : data,
          event,
          sources: [event],
          sourceLabel: 'Benchmark result'
        });
      }
      if (!['observation.received', 'robot.transition'].includes(event.event)) continue;
      const archived = event.event === 'observation.received' && data.source === 'observations.jsonl';
      // A saved scene is environment evidence, even when the policy logs it.
      // Actual history updates have their own update_obs/context records.
      streams.environment.push({
        id: 'environment-record:' + JSON.stringify([event.run_id, event.episode_id, event.event_id]),
        title: event.event === 'robot.transition' ? 'Recorded robot transition' : 'Recorded observation',
        status: 'Recorded',
        timestamp: event.timestamp,
        sequence: event.sequence,
        episode_id: event.episode_id,
        input: own(data, 'action') ? data.action : undefined,
        output: own(data, 'next_observation') ? data.next_observation : own(data, 'record') ? data.record : data,
        event,
        sources: [event],
        sourceLabel: archived ? 'Policy observation record' : 'Environment record',
      });
    }
    for (const event of array(events.runtime)) {
      if (!['decisions', 'action_rejections'].includes(event.event)) continue;
      const rejected = event.event === 'action_rejections';
      streams[rejected ? 'evaluation' : 'execution'].push({
        id: 'action-record:' + JSON.stringify([event.run_id || runKey, event.episode_id, event.event_id]),
        title: rejected ? 'Reject invalid action tensor' : 'Prepare action batch',
        status: 'Recorded',
        timestamp: event.timestamp,
        sequence: event.sequence,
        episode_id: event.episode_id,
        input: undefined,
        output: event.data?.record,
        event,
        sources: [event],
        sourceLabel: 'Action processing record',
        mappingNote: rejected ? 'Saved action validation failure; this does not mean motion occurred.' : 'Saved action conversion and dispatch horizon, after the model response. This is not another model call.',
      });
    }
    for (const [key, rows] of Object.entries(streams)) {
      streams[key] = limit > 0 ? [...new Map(rows.map(row => [row.id, row])).values()]
        .sort(chronology).slice(-limit) : [];
    }
    // Preserve both history budgets so dense simulator calls cannot push model
    // decisions out of the combined module's loaded window.
    streams.execution = [...streams.execution, ...streams.environment.map(row =>
      ({
        ...row,
        executionKind: 'environment'
      }))].sort(chronology);
    delete streams.environment;
    return streams;
  }

  const starts = new Set(['call.started', 'request.submitted', 'shell.session.started']);
  const ends = new Set(['call.completed', 'call.failed', 'response.received', 'shell.session.completed']);
  const occurred = event => {
    const value = Date.parse(event.timestamp);
    return Number.isFinite(value) ? value : 0;
  };
  const chronology = (a, b) => occurred(a) - occurred(b) ||
    String(a.episode_id || '').localeCompare(String(b.episode_id || '')) ||
    (a.sequence || 0) - (b.sequence || 0) || String(a.id || a.event_id).localeCompare(String(b.id || b.event_id));

  // Substages describe operations, not model roles or invented pipeline steps.
  function stageFor(moduleId, row, source) {
    const op = row.event.data?.operation || '',
      kind = row.event.event || '';
    if (row.coordination) return starts.has(source.event) ? ['request', 'Request next decision'] :
      source.event === 'call.failed' ? ['request-error', 'Decision request failed'] : ['handoff', 'Receive action batch'];
    if (moduleId === 'context') {
      if (['update_obs', 'update_obs_batch'].includes(op)) return ['ingest', 'Update observation history'];
      if (['context_window', 'image_budget', 'head_calibration_context'].includes(kind) || /^context\./.test(op || kind)) return ['assemble', 'Assemble model context'];
      if (/read|selected|snapshot|reference/.test(op || kind)) return ['retrieve', 'Retrieve memory / examples'];
      if (/append|save|finaliz|store|write/.test(op || kind)) return ['store', 'Store context'];
      return ['prepare', 'Prepare context'];
    }
    if (moduleId === 'orchestration') {
      if (/reset|episode.started/.test(op || kind)) return ['initialize', 'Initialize workflow'];
      if (/finalize|finished|failed/.test(op || kind)) return ['finish', 'Finish workflow'];
      if (/intervention|recover|repair/.test(op || kind)) return ['recover', 'Coordinate recovery'];
      if (/window|schedule/.test(op || kind)) return ['schedule', 'Schedule execution'];
      return ['plan', 'Plan / coordinate'];
    }
    if (moduleId === 'execution') {
      if (row.executionKind === 'environment') {
        if (op === 'episode_done') return ['status', 'Check environment status'];
        if (kind === 'observation.received') return ['observe', 'Record scene observation'];
        if (['observe', 'get_observation'].includes(op)) return ['observe', 'Acquire observation'];
        if (row.sourceLabel === 'Environment execution receipt') return ['feedback', 'Collect execution feedback'];
        return ['act', 'Execute in environment'];
      }
      if (row.sourceLabel === 'LLM interaction') return ['infer', 'Generate actions / code'];
      if (kind === 'decisions') return ['prepare', 'Prepare action batch'];
      if (row.sourceLabel === 'Policy call' || op === 'predict_actions') return ['predict', 'Predict actions'];
      return ['code', 'Execute code / skill'];
    }
    if (moduleId === 'evaluation') {
      if (/result|score/.test(op || kind)) return ['outcome', 'Read task outcome'];
      if (kind === 'action_rejections') return ['validate', 'Validate actions'];
      return ['verify', 'Verify / evaluate'];
    }
    return /write|publish|revis|freez/.test(op || kind) ? ['revise', 'Update knowledge'] : ['distill', 'Distill experience'];
  }

  function projectTimeline(streams) {
    const steps = new Map();
    for (const [moduleId, rows] of Object.entries(streams))
      for (const row of rows) {
        let sources = array(row.sources).length ? row.sources : [row.event];
        if (row.sourceLabel === 'LLM interaction') {
          // A conversation also includes later tool feedback and SDK telemetry.
          // Those are not another execution of this model call.
          sources = sources.filter(source => source.category === 'llm' &&
            source.operation_id === row.event.operation_id && (starts.has(source.event) || ends.has(source.event)));
          const hasStart = sources.some(source => source.event === 'call.started');
          const hasEnd = sources.some(source => ['call.completed', 'call.failed'].includes(source.event));
          sources = sources.filter(source => !(hasStart && source.event === 'request.submitted') &&
            !(hasEnd && source.event === 'response.received'));
          if (!sources.length) sources = [row.event];
        }
        for (const source of sources) {
          if (['method.configured', 'method.profile', 'capabilities.registered'].includes(source.event)) continue;
          const id = JSON.stringify([source.run_id || '', source.episode_id, source.category,
            source.event_id ?? row.id
          ]);
          const phase = starts.has(source.event) ? 'start' : ends.has(source.event) ? 'end' : 'record';
          const step = {
            id,
            moduleId,
            rowId: row.id,
            timestamp: source.timestamp || row.timestamp,
            episode_id: source.episode_id ?? row.episode_id,
            sequence: source.sequence ?? row.sequence,
            source,
            phase,
            pending: row.status === 'Running',
            row,
            snapshot: phase === 'start' ? {
              ...row,
              status: 'Running',
              output: undefined,
              error: undefined,
              duration_ms: undefined,
              event: source,
              sources: [source],
              timestamp: source.timestamp || row.timestamp
            } : {
              ...row,
              timestamp: source.timestamp || row.timestamp
            }
          };
          [step.stageId, step.stageLabel] = stageFor(moduleId, row, source);
          // A simulator source keeps its execution stage if also listed as a
          // generic receipt. One source event occupies one timeline step.
          if (!steps.has(id) || row.executionKind === 'environment') steps.set(id, step);
        }
      }
    return [...steps.values()].sort(chronology);
  }

  function projectFlow(timeline) {
    const stages = [];
    for (const [index, step] of timeline.entries()) {
      const previous = stages.at(-1),
        key = `${step.moduleId}:${step.stageId}`;
      // A caller entering/returning around its children remains two boundaries.
      if (previous && previous.key === key && previous.episode_id === step.episode_id &&
        !previous.failed && step.snapshot.status !== 'Failed') {
        previous.end = index;
        previous.step = step;
        previous.records++;
      } else stages.push({
        key,
        moduleId: step.moduleId,
        stageId: step.stageId,
        label: step.stageLabel,
        episode_id: step.episode_id,
        start: index,
        end: index,
        step,
        records: 1,
        repeats: 1,
        failed: step.snapshot.status === 'Failed'
      });
    }
    // Only fold literal repetitions of the low-level execution loop. Model
    // decisions, memory retrieval, learning and failed operations never fold.
    const loopKeys = new Set(['execution:act', 'execution:observe', 'execution:status', 'context:ingest']);
    const result = [];
    for (let i = 0; i < stages.length;) {
      let width = 0,
        repeats = 1;
      for (let size = 2; size <= 6 && i + size * 2 <= stages.length; size++) {
        const pattern = stages.slice(i, i + size);
        if (!pattern.every(item => loopKeys.has(item.key) && !item.failed) ||
          !pattern.some(item => item.key === 'execution:act')) continue;
        let count = 1;
        while (i + (count + 1) * size <= stages.length && pattern.every((item, j) => {
            const next = stages[i + count * size + j];
            return next.key === item.key && next.episode_id === item.episode_id && !next.failed;
          })) count++;
        if (count > 1) {
          width = size;
          repeats = count;
          break;
        }
      }
      if (!width) {
        result.push(stages[i++]);
        continue;
      }
      const end = i + width * repeats,
        last = stages.slice(end - width, end);
      result.push(...last.map((item, j) => ({
        ...item,
        repeats,
        loopStart: stages[i].start,
        loopEnd: stages[end - 1].end,
        loopFirst: j === 0
      })));
      i = end;
    }
    return result;
  }

  function projectCycles(timeline) {
    const requests = timeline.filter(step => step.row.coordination && step.phase === 'start');
    const contexts = timeline.filter(step => step.row.event.event === 'context_window');
    const boundaries = new Set((requests.length ? requests : contexts.length ? contexts :
      timeline.filter(step => step.moduleId === 'execution' && step.row.sourceLabel === 'LLM interaction' && step.phase === 'start')).map(step => step.id));
    const cycles = [];
    for (const [index, step] of timeline.entries()) {
      if (!cycles.length || boundaries.has(step.id) || cycles.at(-1).episode_id !== step.episode_id)
        cycles.push({
          start: index,
          end: index,
          episode_id: step.episode_id,
          timestamp: step.timestamp,
          decision: boundaries.has(step.id)
        });
      else cycles.at(-1).end = index;
      if (Number.isInteger(step.row.event.data?.record?.turn) && step.row.event.event === 'context_window')
        cycles.at(-1).turn = step.row.event.data.record.turn;
    }
    // Initialization and the first observation belong to the first decision
    // cycle. A setup-only cycle would make Play stop before any robot action.
    const combined = [];
    for (const cycle of cycles) {
      const previous = combined.at(-1);
      if (previous && !previous.decision && cycle.decision && previous.episode_id === cycle.episode_id) {
        combined[combined.length - 1] = {
          ...cycle,
          start: previous.start,
          timestamp: previous.timestamp
        };
      } else combined.push(cycle);
    }
    return combined;
  }

  const stopped = status => ['completed', 'error', 'interrupted', 'budget_exhausted', 'incomplete'].includes(status);

  function activeModules(timeline, {
    follow = true,
    stepId,
    execution,
    episodes = {},
    loading = false,
    latestReceived,
    now = Date.now()
  } = {}) {
    const active = new Map();
    if (!follow) {
      const step = timeline.find(item => item.id === stepId);
      if (step) active.set(step.moduleId, 'step');
      return active;
    }
    // Opening a saved run should immediately expose its latest recorded step.
    // While history loads, this is a recorded position, never a live claim.
    if (loading || stopped(execution)) {
      const latest = timeline.at(-1);
      if (latest) active.set(latest.moduleId, loading ? 'loaded-step' : 'latest-step');
      return active;
    }
    if (execution !== 'running') return active;
    const pending = new Map();
    for (const step of timeline) {
      const key = step.moduleId + ':' + step.rowId;
      if (step.phase === 'start' && step.pending) pending.set(key, step);
      if (step.phase === 'end') pending.delete(key);
    }
    for (const step of pending.values()) {
      if (episodes[step.episode_id] && episodes[step.episode_id] !== 'running') continue;
      // A service wrapper waiting for its nested context/model work is not a
      // second actively executing module throughout that entire request.
      if (step.row.coordination && timeline.some(next => next.episode_id === step.episode_id &&
          chronology(next, step) > 0 && next.rowId !== step.rowId)) continue;
      active.set(step.moduleId, 'running');
    }
    // Instant records have no duration. Only a freshly recorded event pulses;
    // loading old history never pretends it is happening now.
    const latest = timeline.at(-1),
      age = latest ? now - occurred(latest) : Infinity;
    if (latest?.phase === 'record' && age >= 0 && age < 1500 &&
      (!episodes[latest.episode_id] || episodes[latest.episode_id] === 'running') && !active.has(latest.moduleId))
      active.set(latest.moduleId, 'recorded');
    // A fast call may start and finish between polls. Expose its arrival as a
    // completed event, never as a fabricated pending call. Initial history has
    // no arrival marker; an actually running operation takes precedence.
    const receivedAge = latestReceived ? now - latestReceived.at : Infinity;
    if (!active.size && latest?.phase === 'end' && latestReceived?.id === latest.id &&
      receivedAge >= 0 && receivedAge < 2500 &&
      (!episodes[latest.episode_id] || episodes[latest.episode_id] === 'running'))
      active.set(latest.moduleId, latest.snapshot.status === 'Failed' ? 'failed' : 'returned');
    return active;
  }

  function moduleState(saved, activity, loading = false, observed = false) {
    if (activity) return {
      active: true,
      label: activity === 'latest-step' ? 'Latest recorded step' : activity === 'loaded-step' ? 'Latest loaded step' : activity === 'returned' ? 'Just returned' : activity === 'failed' ? 'Just failed' : activity === 'step' ? 'Current step' : activity === 'recorded' ? 'Just recorded' : 'Running',
      note: activity === 'latest-step' ? 'This run has stopped. The highlight shows its latest recorded module activity.' : activity === 'loaded-step' ? 'History is loading. The highlight shows the latest module activity loaded so far.' : ['returned', 'failed'].includes(activity) ? 'This completed call just arrived in the live records. The highlight marks its result, not an operation still running.' : activity === 'step' ? 'This module is used at the selected point in the recorded sequence.' : activity === 'recorded' ? 'A new activity record just arrived for this module.' : 'A start is recorded and its matching completion has not arrived.'
    };
    if (loading) return {
      active: false,
      label: 'Reading records',
      note: 'Reading this run’s configuration and recorded activity.'
    };
    if (observed) return {
      active: false,
      label: 'Recorded · not current',
      note: 'This module was used in the loaded history. The current step belongs elsewhere; choose Go to this step to highlight the selected record in the sequence.'
    };
    if (saved?.state === 'disabled') return {
      active: false,
      label: 'Not enabled',
      note: 'This module is not enabled in the saved configuration.'
    };
    if (saved?.state === 'enabled') return {
      active: false,
      label: 'No activity recorded',
      note: 'Configured for this method; no activity has been observed in the loaded records.'
    };
    return {
      active: false,
      label: 'Not recorded',
      note: 'No activity is available in the loaded records for this module.'
    };
  }

  function ioActor(row) {
    const event = row.event || {},
      recorded = event.interaction?.role || event.role;
    if (row.executionKind === 'environment' || row.sourceLabel === 'Environment execution receipt') return 'Environment';
    if (recorded) return String(recorded).replace(/^./, c => c.toUpperCase());
    if (row.sourceLabel === 'LLM interaction') return 'Model';
    if (row.sourceLabel === 'Policy call' || row.sourceLabel === 'Policy service call' || event.data?.service_id === 'policy') return 'Policy';
    if (row.sourceLabel === 'Benchmark result') return 'Benchmark';
    if (event.category === 'benchmark') return 'Environment';
    return event.category === 'runtime' ? 'Runtime' : 'Not recorded';
  }

  // Always show both boundaries, but do not turn a saved result into a request
  // or assign a recipient to a request that was never recorded.
  function describeIO(row, moduleId) {
    const event = row.event || {},
      op = event.data?.operation || '',
      kind = event.event || '';
    const model = row.sourceLabel === 'LLM interaction';
    const call = model || starts.has(kind) || ends.has(kind) ||
      array(row.sources).some(source => starts.has(source.event) || ends.has(source.event));
    let labels = {
      orchestration: ['Planner input', 'Planner output'],
      context: ['Context input', 'Context output'],
      execution: ['Execution input', 'Execution output'],
      evaluation: ['Evaluation input', 'Evaluation result'],
      learning: ['Learning input', 'Learning result'],
    } [moduleId] || ['Call input', 'Call output'];
    let descriptions = ['Saved request data', 'Saved result data'];
    if (model) {
      labels = ['Model input', 'Model output'];
      descriptions = ['Context → model', moduleId === 'execution' ? 'Model → proposed actions / code' : 'Model response'];
    } else if (row.sourceLabel === 'Policy call' || op === 'predict_actions') {
      labels = ['Policy input', 'Policy output'];
      descriptions = ['Observations → policy', 'Policy → proposed actions'];
    } else if (row.sourceLabel === 'Environment execution receipt') {
      labels = ['Tool input', 'Execution feedback'];
      descriptions = ['Saved tool request', 'Simulator → policy'];
    } else if (op === 'episode_done' && event.category === 'benchmark') {
      labels = ['Status request', 'Environment status'];
      descriptions = ['Controller → simulator', 'Whether the episode has ended'];
    } else if (['observe', 'get_observation'].includes(op) || kind === 'observation.received') {
      labels = ['Observation request', 'Observation'];
      descriptions = ['Controller → simulator', 'Camera images and robot state'];
    } else if (row.executionKind === 'environment') {
      labels = ['Action input', kind === 'robot.transition' ? 'Next observation' : 'Execution result'];
      descriptions = ['Controller → simulator', 'Simulator → controller'];
    } else if (['update_obs', 'update_obs_batch'].includes(op)) {
      labels = ['Observation input', 'Update result'];
      descriptions = ['Observation → policy memory', 'Policy service response'];
    } else if (op === 'get_action') {
      labels = ['Decision request', 'Action batch'];
      descriptions = ['Planner → policy service', 'Policy service → controller'];
    } else if (kind === 'decisions') {
      labels = ['Action processing input', 'Action preparation'];
      descriptions = ['Saved conversion input', 'Recorded action conversion and dispatch'];
    } else if (kind === 'code_policy.cell') {
      labels = ['Code input', 'Execution feedback'];
      descriptions = ['Code → runtime', 'Runtime → model'];
    }
    const actor = ioActor(row),
      sections = [],
      result = {
        sections,
        note: ''
      };
    if (row.input !== undefined || call) {
      const noArguments = !model && (row.input === null || (row.input && typeof row.input === 'object' &&
        !Array.isArray(row.input) && Object.keys(row.input).length === 0));
      sections.push({
        kind: 'input',
        label: labels[0],
        value: row.input,
        role: actor,
        direction: 'To',
        description: descriptions[0],
        empty: row.input === undefined || (model && row.input === null) ? 'Input was not saved for this call.' : noArguments ? 'No arguments' : undefined
      });
    } else {
      result.note = row.sourceLabel === 'Environment execution receipt' ?
        'Execution feedback only. The action request is a separate record.' :
        'This record contains a saved result only; it has no separate request input.';
      const missing = row.sourceLabel === 'Environment execution receipt' ? 'No action request was saved with this execution receipt.' :
        kind === 'observation.received' ? 'No separate request was saved with this observation.' :
        'No separate input was saved with this record.';
      sections.push({
        kind: 'input',
        label: labels[0],
        value: undefined,
        role: 'Not recorded',
        direction: 'To',
        description: 'No recorded input or recipient for this result-only record',
        empty: missing
      });
    }
    const empty = row.output === undefined ? row.status === 'Running' ? 'Awaiting response…' :
      row.status === 'Start recorded' ? 'Completion not recorded' : row.error ? 'No result · Call failed.' :
      'Output was not saved for this call.' : undefined;
    let summary;
    if (!model && call && row.status === 'Returned' && row.output === null)
      summary = 'Returned without a value (null)';
    else if (op === 'episode_done' && typeof row.output === 'boolean')
      summary = `${row.output} · ${row.output ? 'Episode has ended' : 'Episode is still running'}`;
    else if (row.sourceLabel === 'Environment execution receipt' && Number.isFinite(row.output?.executed_steps)) {
      const result = row.output,
        parts = [`${result.executed_steps} executed step${result.executed_steps === 1 ? '' : 's'}`];
      if (Number.isFinite(result.dispatched_steps)) parts.push(`${result.dispatched_steps} dispatched`);
      if (Array.isArray(result.executed_step_interval) && result.executed_step_interval.length === 2)
        parts.push('Step interval ' + result.executed_step_interval.join('–'));
      if (Number.isFinite(result.unexecuted_steps)) parts.push(`${result.unexecuted_steps} unexecuted`);
      summary = parts.join(' · ');
    } else if (kind === 'decisions' && row.output) {
      const parts = [];
      if (Array.isArray(row.output.requested_tensor)) parts.push(`${row.output.requested_tensor.length} proposed actions`);
      if (Number.isFinite(row.output.dispatched_steps)) parts.push(`${row.output.dispatched_steps} dispatched steps`);
      if (parts.length) summary = parts.join(' · ');
    }
    sections.push({
      kind: 'output',
      label: labels[1],
      value: row.output,
      role: actor,
      direction: 'From',
      description: descriptions[1],
      empty,
      summary
    });
    if (row.error) sections.push({
      kind: 'error',
      label: 'Error',
      value: row.error,
      role: actor,
      direction: 'From',
      description: 'Recorded failure'
    });
    return result;
  }

  // Compact facts from this payload only. Attachments stay references until
  // opened in the full reader; their shapes are not reconstructed values.
  function ioFields(value) {
    const fields = [],
      limit = 24;
    const names = {
      step: 'Control step',
      turns: 'Model turns',
      turn: 'Decision',
      max_episode_steps: 'Step budget',
      state: 'Robot state',
      action: 'Action',
      actions: 'Proposed actions',
      requested_tensor: 'Proposed action tensor',
      left_arm_joint_state: 'Left arm joints',
      right_arm_joint_state: 'Right arm joints',
      left_ee_pose: 'Left end-effector pose',
      right_ee_pose: 'Right end-effector pose',
      left_ee_joint_state: 'Left gripper',
      right_ee_joint_state: 'Right gripper',
      cam_head: 'Head camera',
      cam_left_wrist: 'Left wrist camera',
      cam_right_wrist: 'Right wrist camera',
      instruction: 'Task',
      model: 'Model',
      effort: 'Reasoning effort',
      reasoning_effort: 'Reasoning effort',
      frequency: 'Control frequency',
      predicted_steps: 'Proposed steps',
      dispatched_steps: 'Dispatched steps',
      executed_steps: 'Executed steps',
      unexecuted_steps: 'Unexecuted steps',
      executed_step_interval: 'Executed step interval',
      status: 'Status',
      success: 'Success',
      score: 'Score',
      retained_chunks: 'Retained chunks',
      execution_note: 'Execution note',
      stop_reason: 'Stop reason',
      env_idx: 'Environment',
      input_tokens: 'Input tokens',
      output_tokens: 'Output tokens',
      total_tokens: 'Total tokens',
      cached_tokens: 'Cached input tokens',
      reasoning_tokens: 'Reasoning tokens',
    };
    const label = key => names[key] || String(key).replace(/_/g, ' ').replace(/^./, c => c.toUpperCase());
    const number = value => Number.isFinite(value) ? String(Number(value.toPrecision(5))) : String(value);

    function compact(item) {
      if (item === null) return 'null';
      if (typeof item === 'number') return number(item);
      if (typeof item !== 'object') return String(item).replace(/\s+/g, ' ').slice(0, 240);
      if (item.artifact_ref) {
        const shape = array(item.shape),
          type = item.dtype || item.encoding || 'data';
        return `Saved ${type}${shape.length ? ' · shape ' + shape.join(' × ') : ''}`;
      }
      if (Array.isArray(item)) {
        if (!item.length) return 'Empty list';
        if (item.every(x => x === null || ['number', 'boolean', 'string'].includes(typeof x)))
          return item.slice(0, 8).map(x => typeof x === 'number' ? number(x) : String(x)).join(', ') +
            (item.length > 8 ? ` … (${item.length} values)` : '');
        if (Array.isArray(item[0])) return `${item.length} rows · ${item[0].length} values in first row`;
        return `${item.length} saved items`;
      }
      return Object.keys(item).slice(0, 5).map(label).join(' · ') || 'Empty object';
    }

    function add(key, item) {
      if (fields.length < limit && item !== undefined) fields.push({
        label: key,
        value: compact(item)
      });
    }
    const skip = new Set(['prompt', 'text', 'code', 'stdout', 'reason', 'instruction', 'call_id', 'request_id',
      'operation_id', 'session_id', 'thread_id', 'id', 'head_calibration_context'
    ]);
    const wrappers = new Set(['obs', 'observation', 'state', 'astra_meta', 'additional_info', 'record',
      'usage', 'input_tokens_details', 'output_tokens_details'
    ]);

    function walk(item, depth = 0) {
      if (!item || typeof item !== 'object' || fields.length >= limit) return;
      if (item.artifact_ref) {
        add('Attachment', item);
        return;
      }
      if (Array.isArray(item)) {
        add('Values', item);
        return;
      }
      for (const [key, child] of Object.entries(item)) {
        if (fields.length >= limit) break;
        if (key === 'prompt' && typeof child === 'string') {
          add('Prompt length', `${child.length.toLocaleString('en-US')} characters`);
          continue;
        }
        if (skip.has(key)) continue;
        if (['images', 'vision', 'prompt_images'].includes(key) && child && typeof child === 'object') {
          if (Array.isArray(child)) add('Images', `${child.length} saved images`);
          else add('Cameras', Object.keys(child).map(label).join(' · '));
        } else if (key === 'schema' && child?.properties) {
          add('Response fields', Object.keys(child.properties).join(' · '));
        } else if (key === 'tools' && Array.isArray(child)) {
          add('Available tools', child.map(tool => toolName(tool) || tool?.type || 'Tool').join(' · '));
        } else if (key === 'tool_choice' && child && typeof child === 'object') {
          add('Tool choice', toolName(child) || child.type || compact(child));
        } else if (['input', 'messages'].includes(key) && Array.isArray(child)) {
          const counts = new Map();
          for (const message of child)
            if (message?.role) counts.set(message.role, (counts.get(message.role) || 0) + 1);
          add('Messages', `${child.length} saved messages${counts.size ? ' · ' + [...counts].map(([role, count]) => `${role}: ${count}`).join(' · ') : ''}`);
        } else if (key === 'output' && Array.isArray(child)) {
          for (const call of child.filter(x => x?.type === 'function_call')) {
            add('Requested tool', call.name);
            let args = call.arguments;
            if (typeof args === 'string' && args.length <= 100000) {
              try {
                args = JSON.parse(args);
              } catch {
                /* Keep malformed arguments in the full reader. */
              }
            }
            if (args && typeof args === 'object') walk(args, depth + 1);
          }
        } else if (wrappers.has(key) && child && typeof child === 'object' && !child.artifact_ref && depth < 3) {
          if (typeof child.instruction === 'string') add('Task', child.instruction);
          walk(child, depth + 1);
        } else add(label(key), child);
      }
    }
    walk(value);
    const priority = ['Task', 'Model turns', 'Control step', 'Step budget', 'Cameras', 'Images', 'Model', 'Reasoning effort',
      'Prompt length', 'Messages', 'Requested tool', 'Tool choice', 'Available tools', 'Response fields'
    ];
    const rank = field => {
      const index = priority.indexOf(field.label);
      return index < 0 ? priority.length : index;
    };
    return fields.sort((a, b) => rank(a) - rank(b));
  }

  // The inspector is an overview. Detailed arrays and payloads belong in the
  // full reader, so each boundary gets a short summary and one context line.
  function summarizeIO(section, row) {
    const value = section.value,
      trim = text => String(text).replace(/\s+/g, ' ').slice(0, 240);
    if (section.empty || section.summary) return {
      text: section.empty || section.summary,
      context: ''
    };
    if (value === null || typeof value !== 'object')
      return {
        text: value === null ? 'Empty result (null)' : trim(value),
        context: ''
      };
    const facts = ioFields(value),
      fields = Object.fromEntries(facts.map(field => [field.label, field.value]));
    const raw = value.obs || value.observation || value.record || value;
    const task = raw.instruction || fields.Task;
    const cameraCount = fields.Cameras ? fields.Cameras.split(' · ').length : null;
    const robotState = facts.some(field => /^(Left|Right) (arm joints|gripper|end-effector pose)$/.test(field.label));
    if (row.sourceLabel === 'LLM interaction') {
      if (section.kind === 'input') {
        return {
          text: fields.Messages || (value.prompt || value.messages || value.input ? 'Task instructions and model context' : 'Structured model input'),
          context: [fields.Images, fields['Available tools'] && 'Tools: ' + fields['Available tools'],
            fields['Response fields'] && 'Response: ' + fields['Response fields']
          ].filter(Boolean).slice(0, 2).join(' · ')
        };
      }
      const call = array(value.output).find(item => item?.type === 'function_call');
      let args = call?.arguments || value;
      if (typeof args === 'string' && args.length <= 100000) {
        try {
          args = JSON.parse(args);
        } catch {
          /* The full reader preserves malformed output. */
        }
      }
      if (Array.isArray(args?.actions)) return {
        text: `${args.actions.length} proposed action${args.actions.length === 1 ? '' : 's'}${call?.name ? ' · ' + call.name : ''}`,
        context: args.execution_note ? trim(args.execution_note) : 'Model proposal; execution is recorded separately',
      };
    }
    if (cameraCount !== null || raw.state && task) {
      const step = fields['Control step'];
      return {
        text: task ? trim(task) : 'Recorded scene observation',
        context: [
          step !== undefined && `Step ${step}${fields['Step budget'] ? ' / ' + fields['Step budget'] : ''}`,
          cameraCount !== null ? `${cameraCount} camera${cameraCount === 1 ? '' : 's'}` : fields.Images,
          robotState && 'Robot state recorded',
        ].filter(Boolean).join(' · ')
      };
    }
    if (robotState && section.kind === 'input') return {
      text: facts.filter(field => /^(Left|Right) (arm joints|gripper|end-effector pose)$/.test(field.label)).map(field => field.label).join(' · '),
      context: 'Recorded robot commands · Full values in details',
    };
    if (section.kind === 'output' && Array.isArray(value) && ['get_action', 'predict_actions'].includes(row.event?.data?.operation))
      return {
        text: `${value.length} proposed action${value.length === 1 ? '' : 's'}`,
        context: 'Policy response; execution is recorded separately'
      };
    if (row.event?.data?.operation === 'finalize' && section.kind === 'output') return {
      text: [fields['Model turns'] !== undefined && `${fields['Model turns']} model turns`,
        fields['Control step'] !== undefined && `Final control step ${fields['Control step']}`
      ].filter(Boolean).join(' · ') || 'Saved session result',
      context: '',
    };
    const textKey = ['text', 'instruction', 'content', 'code', 'stdout', 'reason', 'prompt'].find(key => typeof value[key] === 'string' && value[key]);
    const brief = facts.filter(field => !/tokens$|Prompt length|Reasoning effort|^Model$/.test(field.label))
      .slice(0, 3).map(field => `${field.label}: ${field.value}`).join(' · ');
    return {
      text: textKey ? trim(value[textKey]) : brief || (Array.isArray(value) ? `${value.length} recorded items` : 'Structured response'),
      context: textKey ? trim(brief) : ''
    };
  }

  root.RoboUseFramework = {
    projectFramework,
    projectTimeline,
    projectFlow,
    projectCycles,
    activeModules,
    moduleState,
    describeIO,
    ioFields,
    summarizeIO
  };
  if (typeof module !== 'undefined' && module.exports) module.exports = root.RoboUseFramework;
  if (typeof document === 'undefined' || !document.getElementById('framework')) return;

  const byId = id => document.getElementById(id);
  const make = (tag, className = '', text) => {
    const element = document.createElement(tag);
    element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
  };
  // Fixed decorative SVG geometry; no recorded data is inserted into SVG/HTML.
  const icons = {
    context: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
    orchestration: '<circle cx="5" cy="5" r="2"/><circle cx="5" cy="12" r="2"/><circle cx="5" cy="19" r="2"/><path d="M5 7v3M5 14v3M11 5h10M11 12h10M11 19h10"/>',
    execution: '<path d="M3 22h12M5 22v-4h8v4M8 18l2-8M12 7l5-3M19 6v5M17 11h4l1.5 4-2 2M17 11l-1.5 4 2 2"/><circle cx="10" cy="8" r="2"/><circle cx="19" cy="4" r="2"/>',
    learning: '<path d="M3 3v18h18M7 16l5-6 4 3 5-8M16 5h5v5"/>',
    evaluation: '<path d="M12 2l8 3v7c0 5-8 10-8 10S4 17 4 12V5zM8 12l3 3 5-6"/>',
  };
  const ui = {
    context: '',
    data: null,
    error: '',
    request: null,
    loading: false,
    lastFetch: 0,
    streams: {},
    timeline: [],
    cycles: [],
    cycleIndex: null,
    latestReceived: null,
    follow: false,
    stepId: null,
    playing: null,
    active: new Map(),
    positionSource: 'scene',
    sceneFrame: null,
    events: new Map(),
    dialogues: new Map(),
    revision: 0,
    selected: 'context',
    selectedCall: null,
    chosen: false,
    streamKey: '',
    inspectorKey: '',
    detailKey: '',
    wasMore: false
  };
  const contextKey = () => state.key ? JSON.stringify([state.key, state.episode, state.generation]) : '';
  const currentStep = () => ui.follow ? ui.timeline.findLast(step =>
      ui.active.get(step.moduleId) === 'running' && step.phase === 'start' && step.pending ||
      ui.active.get(step.moduleId) === 'recorded' && step === ui.timeline.at(-1)) || ui.timeline.at(-1) :
    ui.timeline.find(step => step.id === ui.stepId);
  const selectedRow = () => {
    const step = currentStep();
    const row = !ui.chosen && step ? (ui.follow ? step.row : step.snapshot) :
      ui.selectedCall ? array(ui.streams[ui.selected]).find(item => item.id === ui.selectedCall) : array(ui.streams[ui.selected]).at(-1);
    if (ui.follow && row?.status === 'Running' && (stopped(state.executionStatus) || state.more))
      return {
        ...row,
        status: 'Start recorded'
      };
    return row;
  };
  const savedRole = id => array(ui.data?.roles).find(role => role.id === id);
  const statusFor = id => moduleState(savedRole(id), ui.active.get(id), ui.loading && !ui.data, array(ui.streams[id]).length > 0);
  const navigation = () => ui.timeline.map((step, index) => ({
    step,
    start: index,
    end: index
  }));
  const eventIndex = step => ui.timeline.findIndex(item => item.id === step?.id);
  const cycleFor = step => ui.cycles.findIndex(cycle => {
    const index = ui.timeline.findIndex(item => item.id === step?.id);
    return index >= cycle.start && index <= cycle.end;
  });

  // A short moving highlight follows the same fixed route as its base line.
  // It is decorative: the recorded sequence remains the source of state.
  for (const line of document.querySelectorAll('.fw-link-line')) {
    const packet = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    packet.setAttribute('class', 'fw-link-packet');
    packet.setAttribute('d', line.getAttribute('d'));
    packet.setAttribute('pathLength', '100');
    // Keep the tip in the same color scope as the line. Shared SVG markers do
    // not consistently inherit context-stroke in embedded Chromium browsers.
    const length = line.getTotalLength(),
      end = line.getPointAtLength(length);
    const before = line.getPointAtLength(Math.max(0, length - 1));
    const angle = Math.atan2(end.y - before.y, end.x - before.x) * 180 / Math.PI;
    const tip = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    tip.setAttribute('class', 'fw-arrow-head');
    tip.setAttribute('d', 'M-6 -3.5L0 0L-6 3.5L-4.5 0Z');
    tip.setAttribute('transform', `translate(${end.x} ${end.y}) rotate(${angle})`);
    line.after(packet, tip);
  }

  for (const [id, title, description] of definitions) {
    const button = make('button', 'fw-node');
    button.type = 'button';
    button.dataset.module = id;
    button.setAttribute('aria-controls', 'framework-io');
    button.setAttribute('aria-pressed', 'false');
    const icon = make('span', 'fw-node-icon');
    icon.setAttribute('aria-hidden', 'true');
    icon.innerHTML = '<svg viewBox="0 0 24 24">' + icons[id] + '</svg>';
    const copy = make('span', 'fw-node-copy');
    copy.append(make('span', 'fw-node-title', title), make('span', 'fw-node-description', description));
    button.append(icon, copy);
    button.addEventListener('click', () => {
      stopPlayback();
      ui.selected = id;
      ui.selectedCall = null;
      ui.chosen = currentStep()?.moduleId !== id;
      byId('framework-dialog').close();
      render();
    });
    byId('framework-nodes').append(button);
  }

  function render() {
    ui.active = activeModules(ui.timeline, {
      follow: ui.follow,
      stepId: ui.stepId,
      execution: state.executionStatus,
      episodes: state.episodeStatuses,
      loading: state.more,
      latestReceived: ui.latestReceived
    });
    const step = currentStep();
    const cycleIndex = ui.cycleIndex ?? cycleFor(step),
      cycle = ui.cycles[cycleIndex];
    const position = ui.timeline.findIndex(item => item.id === step?.id);
    const past = cycle ? ui.timeline.slice(cycle.start, Math.min(cycle.end, position) + 1) : [];
    if (!ui.chosen && step) {
      ui.selected = step.moduleId;
      ui.selectedCall = step.rowId;
    }
    byId('framework').dataset.module = step?.moduleId || '';
    document.querySelector('.fw-inspector').dataset.module = ui.selected;
    for (const [id, title] of definitions) {
      const button = byId('framework-nodes').querySelector(`[data-module="${id}"]`);
      const status = statusFor(id);
      button.classList.toggle('active', status.active);
      button.setAttribute('aria-pressed', String(id === ui.selected));
      button.setAttribute('aria-label', `${title} · ${status.label}`);
      const latest = ui.timeline.findLast(item => item.moduleId === id);
      button.title = latest ? `${title} · Latest recorded: ${latest.stageLabel} · ${time(latest.timestamp)}` : `${title} · No recorded activity`;
    }
    const trace = new Set();
    for (let i = 1; i < past.length; i++) {
      if (past[i - 1].moduleId !== past[i].moduleId) trace.add(past[i - 1].moduleId + '-' + past[i].moduleId);
    }
    let previous = past.findLast(item => item.moduleId !== step?.moduleId);
    for (const edge of document.querySelectorAll('.fw-links [data-flow]')) {
      const visited = trace.has(edge.dataset.flow);
      const current = edge.dataset.flow === `${previous?.moduleId}-${step?.moduleId}` && visited;
      for (const element of [edge, edge.closest('.fw-connection')]) {
        element.classList.toggle('visited', visited);
        element.classList.toggle('current', current);
      }
    }
    document.querySelector('.fw-connections').classList.toggle('is-flowing', !!ui.playing ||
      ui.follow && !state.paused && state.executionStatus === 'running' && ui.active.has(step?.moduleId));
    const manifest = state.runs.find(run => run.key === state.key)?.manifest;
    const method = manifest ? methodTitle(manifest) : ui.data?.method?.label || '';
    byId('framework-method').textContent = method;
    byId('framework-method').hidden = !method;
    byId('framework-notice').textContent = ui.error ? 'Module configuration could not be refreshed. Saved activity remains available.' : '';
    byId('framework-notice').hidden = !ui.error;
    byId('framework-refresh').disabled = !state.key || ui.loading;
    renderTimeline();
    renderInspector();
    if (ui.positionSource === 'framework' && step)
      root.RoboUseScene?.setPosition(step, {
        follow: ui.follow
      });
  }

  function renderTimeline() {
    const step = currentStep(),
      index = eventIndex(step);
    const unavailable = !ui.timeline.length || state.more;
    const mode = state.more ? `Loading history · ${ui.follow ? 'Latest loaded step' : 'Recorded step'}` : ui.follow ?
      state.paused ? 'Updates paused' : state.executionStatus === 'running' ? 'Following live activity' :
      state.executionStatus === 'completed' ? 'Run finished · Latest recorded step' :
      stopped(state.executionStatus) ? 'Run stopped · Latest recorded step' : 'Latest recorded activity' : ui.playing ? 'Playback' : 'Recorded step';
    const cycle = ui.cycles[cycleFor(step)];
    byId('framework-position').textContent = mode + (step ? ` · ${index + 1} / ${ui.timeline.length} events${cycle?.turn ? ' · Decision ' + cycle.turn : ''}` : '');
    byId('framework-step-title').textContent = step ? `${time(step.timestamp)} · ${step.stageLabel} · ${step.row.title} · ${
      ui.follow && stopped(state.executionStatus) && step.pending ? 'Start recorded · Completion not recorded' :
      step.phase === 'start' ? 'Started' : step.snapshot.status}` : 'Waiting for activity records';
    const seek = byId('framework-seek');
    seek.max = Math.max(0, ui.timeline.length - 1);
    seek.value = Math.max(0, index);
    seek.disabled = unavailable;
    seek.setAttribute('aria-valuetext', step ? `Event ${index + 1}: ${step.row.title}, ${time(step.timestamp)}` : 'No recorded events');
    byId('framework-play').disabled = unavailable;
    byId('framework-play').textContent = ui.playing ? 'Pause' : 'Play';
    byId('framework-play').title = ui.playing ? 'Pause playback' : 'Play this trajectory from the current position';
    byId('framework-play').setAttribute('aria-pressed', String(!!ui.playing));
    byId('framework-previous').disabled = unavailable || index <= 0;
    byId('framework-next').disabled = unavailable || index >= ui.timeline.length - 1;
    byId('framework-follow').disabled = !state.key;
    byId('framework-follow').setAttribute('aria-pressed', String(ui.follow));
  }

  function stopPlayback() {
    clearInterval(ui.playing);
    ui.playing = null;
  }

  function selectStep(index) {
    const step = ui.timeline[index];
    if (!step) return;
    ui.follow = false;
    ui.stepId = step.id;
    ui.chosen = false;
    ui.positionSource = 'framework';
    ui.cycleIndex = cycleFor(step);
    byId('framework-dialog').close();
    render();
  }

  function selectPlaybackEntry(entry) {
    const index = ui.timeline.findIndex(step => step.id === entry.step.id);
    if (index < 0) return false;
    if (!entry.frame) {
      selectStep(index);
      return true;
    }
    if (!root.RoboUseScene?.setFrame(entry.frame)) return false;
    const step = ui.timeline[index];
    ui.follow = false;
    ui.stepId = step.id;
    ui.chosen = false;
    ui.positionSource = 'scene';
    ui.sceneFrame = entry.frame;
    ui.cycleIndex = cycleFor(step);
    byId('framework-dialog').close();
    render();
    return true;
  }

  function renderInspector() {
    const row = selectedRow(),
      status = statusFor(ui.selected);
    const key = JSON.stringify([ui.context, ui.streamKey, ui.selected, ui.selectedCall, ui.chosen, ui.follow, ui.stepId, status, ui.data?.source]);
    if (key === ui.inspectorKey) return;
    ui.inspectorKey = key;
    byId('framework-selected-title').textContent = definitions.find(([id]) => id === ui.selected)[1];
    const badge = byId('framework-selected-state');
    badge.textContent = status.label;
    badge.className = 'fw-state' + (status.active ? ' active' : '');
    badge.title = status.note;
    byId('framework-inspect').disabled = !row;
    byId('framework-go-to-step').disabled = !row || !ui.timeline.some(step => step.rowId === row.id);
    const body = byId('framework-io');
    body.replaceChildren();
    if (!row) {
      body.append(make('p', 'fw-empty', ui.selectedCall ?
        'This activity is outside the loaded history window. Select an available interaction or reload history.' :
        'No input or output is available yet. Saved interactions will appear here as this module is used.'));
    } else {
      const meta = make('div', 'fw-io-meta');
      const selectedStage = stageFor(ui.selected, row, row.event);
      const view = row.event.interaction || {};
      const role = make('span', 'fw-io-role', ioActor(row));
      role.title = view.role || row.event.role ? 'Recorded role' : 'Interaction source';
      meta.append(role, make('strong', 'fw-io-stage', !ui.chosen && currentStep() ? currentStep().stageLabel : selectedStage[1]));
      const details = make('div', 'fw-io-meta-details');
      details.append(make('span', row.status === 'Failed' ? 'failed' : '', row.status), make('time', '', time(row.timestamp)),
        make('span', '', view.model || row.input?.model || row.sourceLabel));
      if (Number.isInteger(view.step)) details.append(make('span', '', `Step ${view.step}`));
      if (Number.isFinite(row.duration_ms)) details.append(make('span', '', `${(row.duration_ms / 1000).toFixed(2)}s`));
      meta.append(details);
      body.append(meta);
      for (const section of describeIO(row, ui.selected).sections) {
        const block = make('section', 'fw-io-block ' + section.kind);
        block.title = section.description;
        const summary = summarizeIO(section, row);
        const heading = make('h4', 'fw-io-heading');
        const boundary = make('span', 'fw-io-boundary', `${section.direction}: ${section.role}`);
        boundary.title = section.kind === 'input' ? 'Input recipient role or service' : 'Output source role or service';
        heading.append(make('span', '', section.kind === 'input' ? 'Input' : section.kind === 'output' ? 'Output' : 'Error'), boundary);
        block.append(heading, make('p', 'fw-io-summary', summary.text));
        if (summary.context) block.append(make('p', 'fw-io-context', summary.context));
        body.append(block);
      }
    }
    if (byId('framework-dialog').open) renderDetail();
  }

  function renderDetail() {
    const row = selectedRow();
    const key = JSON.stringify([ui.context, ui.selected, row]);
    if (key === ui.detailKey) return;
    ui.detailKey = key;
    const dialog = byId('framework-dialog'),
      scroll = dialog.scrollTop;
    const body = byId('framework-detail-body');
    body.replaceChildren();
    byId('framework-detail-module').textContent = definitions.find(([id]) => id === ui.selected)[1];
    byId('framework-detail-title').textContent = row?.title || 'Interaction outside loaded history';
    if (!row) {
      body.append(make('p', 'fw-empty', 'This interaction is no longer in the loaded history window.'));
      return;
    }
    const meta = make('dl', 'detail-meta');
    for (const [label, value] of [
        ['Status', row.status],
        ['Time', date(row.timestamp)],
        ['Trajectory', row.episode_id],
        ['Source', row.sourceLabel]
      ])
      if (value) meta.append(make('dt', '', label), make('dd', '', value));
    body.append(meta);
    if (row.mappingNote) body.append(make('p', 'fw-selection-note', row.mappingNote));
    const presentation = describeIO(row, ui.selected);
    if (presentation.note) body.append(make('p', 'fw-selection-note', presentation.note));
    for (const {
        kind,
        label,
        value,
        role,
        direction,
        description,
        empty,
        summary
      }
      of presentation.sections) {
      if (empty || (summary && typeof value === 'boolean')) {
        const missing = make('section', 'fw-empty');
        missing.append(make('strong', '', label), make('p', 'fw-selection-note', `${direction}: ${role}`), make('p', '', empty || summary));
        body.append(missing);
      } else if (row.sourceLabel === 'LLM interaction' && kind !== 'error') {
        const section = make('section', 'dialogue-section');
        section.append(make('h3', '', label), make('p', 'fw-selection-note', `${direction}: ${role} · ${description}`),
          renderLLMContent(value, state.key, label, kind === 'input' ? {
            imageContext: row.event.interaction?.input_image_context || []
          } : {}));
        body.append(section);
      } else {
        body.append(make('p', 'fw-selection-note', `${direction}: ${role} · ${description}`));
        body.append(renderPolicyContent(value, state.key, {
          label,
          operation: row.event.data?.operation || '',
          actions: kind === 'output' && (row.sourceLabel === 'Policy call' || row.event.data?.operation === 'predict_actions')
        }));
      }
    }
    if ((ui.follow || ui.chosen || currentStep()?.phase !== 'start') && (row.event.interaction || row.sourceLabel === 'Policy call')) {
      const open = make('button', 'secondary', row.event.interaction ? 'Open full model interaction' : 'Open policy interaction');
      open.type = 'button';
      open.addEventListener('click', () => {
        dialog.close();
        if (row.event.interaction) showDialogue(row.event);
        else showEvent(state.events.policy.find(event => identity(event) === identity(row.event)) || row.event);
      });
      body.append(open);
    }
    const sources = make('details', 'developer-details');
    sources.append(make('summary', '', 'Source records'), renderValue(row.sources, 'Recorded events', state.key, 3, true));
    body.append(sources);
    dialog.scrollTop = scroll;
  }

  async function refresh(force = false) {
    const context = contextKey();
    if (!context || ui.request?.context === context || (!force && Date.now() - ui.lastFetch < 15000)) return;
    const request = {
      context,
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
        signal: AbortSignal.timeout(12000)
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
      if (context !== contextKey()) return;
      ui.data = data;
      ui.error = '';
    } catch (error) {
      if (context === contextKey()) ui.error = error.message;
    } finally {
      if (ui.request === request) ui.request = null;
      if (context === contextKey()) {
        ui.loading = false;
        render();
      }
    }
  }

  function update(event) {
    const context = contextKey();
    if (context !== ui.context) {
      stopPlayback();
      Object.assign(ui, {
        context,
        data: null,
        error: '',
        loading: false,
        lastFetch: 0,
        streams: {},
        timeline: [],
        cycles: [],
        cycleIndex: null,
        latestReceived: null,
        follow: false,
        stepId: null,
        active: new Map(),
        selected: 'context',
        selectedCall: null,
        chosen: false,
        positionSource: 'scene',
        sceneFrame: null,
        events: new Map(),
        dialogues: new Map(),
        revision: 0,
        streamKey: '',
        inspectorKey: '',
        detailKey: '',
        wasMore: false
      });
      byId('framework-dialog').close();
      render();
      if (context) void refresh(true);
    }
    if (!context) return;
    // The compact event panels retain a moving window. Playback needs the full
    // chronology, including the first frames, so archive incoming batches before
    // that window can discard older records.
    for (const reset of event?.detail?.resets || []) {
      for (const [id, record] of ui.events)
        if (record.category === reset.category && record.episode_id === reset.episode_id) ui.events.delete(id);
      if (reset.category === 'llm')
        for (const [id, record] of ui.dialogues)
          if (record.episode_id === reset.episode_id) ui.dialogues.delete(id);
    }
    const incoming = event?.detail?.events || Object.values(state.events).flatMap(rows =>
      rows.flatMap(record => record.policyCall?.sources || [record]));
    for (const record of incoming) ui.events.set(
      JSON.stringify([record.category, record.episode_id, record.event_id]), record);
    for (const record of llmState.items) ui.dialogues.set(identity(record), record);
    if (event?.detail?.events?.length || event?.detail?.resets?.length) ui.revision++;
    const key = JSON.stringify([context, state.cursor, llmState.cursor, ui.revision]);
    if (key !== ui.streamKey) {
      const previousLatest = ui.timeline.at(-1);
      ui.streamKey = key;
      const events = {};
      for (const record of ui.events.values())(events[record.category] ||= []).push(record);
      ui.streams = projectFramework({
        events,
        dialogues: [...ui.dialogues.values()],
        runKey: state.key,
        limit: Infinity
      });
      ui.timeline = projectTimeline(ui.streams);
      const latest = ui.timeline.at(-1);
      if (previousLatest && latest && !state.more && !ui.wasMore && latest.id !== previousLatest.id && chronology(latest, previousLatest) > 0)
        ui.latestReceived = {
          id: latest.id,
          at: Date.now()
        };
      ui.cycles = projectCycles(ui.timeline);
      if (!ui.follow && ui.positionSource === 'scene') {
        ui.sceneFrame = root.RoboUseScene?.getSelected() || ui.sceneFrame;
        ui.stepId = ui.sceneFrame ? root.RoboUsePlayback.stepForFrame(ui.timeline, ui.sceneFrame)?.id || null :
          ui.timeline[0]?.id || null;
      } else if (!ui.follow && !ui.timeline.some(step => step.id === ui.stepId)) {
        stopPlayback();
        ui.stepId = ui.timeline[0]?.id || null;
      }
      if (!ui.follow) ui.cycleIndex = cycleFor(currentStep());
    }
    render();
    if (ui.wasMore && !state.more && !state.paused) void refresh(true);
    ui.wasMore = state.more;
  }

  byId('framework-go-to-step').addEventListener('click', () => {
    const row = selectedRow(),
      index = ui.timeline.findLastIndex(step => step.rowId === row?.id);
    if (index >= 0) {
      stopPlayback();
      selectStep(index);
    }
  });
  byId('framework-inspect').addEventListener('click', () => {
    const row = selectedRow();
    if (!row) return;
    stopPlayback();
    ui.selectedCall = row.id;
    ui.chosen = ui.follow || ui.chosen;
    ui.detailKey = '';
    render();
    renderDetail();
    byId('framework-dialog').showModal();
  });
  byId('framework-previous').addEventListener('click', () => {
    stopPlayback();
    selectStep(eventIndex(currentStep()) - 1);
  });
  byId('framework-next').addEventListener('click', () => {
    stopPlayback();
    selectStep(eventIndex(currentStep()) + 1);
  });
  byId('framework-seek').addEventListener('input', event => {
    stopPlayback();
    selectStep(Number(event.target.value));
  });
  byId('framework-play').addEventListener('click', () => {
    if (ui.playing) {
      stopPlayback();
      render();
      return;
    }
    const episode_id = currentStep()?.episode_id ?? root.RoboUseScene?.getSelected()?.event.episode_id;
    const frames = root.RoboUseScene?.getFrames() || [];
    const entries = root.RoboUsePlayback.playbackEntries(ui.timeline, navigation(), frames, {
      episode_id
    });
    const index = ui.timeline.findIndex(step => step.id === currentStep()?.id);
    const frame = root.RoboUseScene?.getSelected();
    let position = entries.findIndex(item => item.index === index && item.frame?.identity === frame?.identity);
    if (position < 0) position = entries.findIndex(item => item.index >= index);
    if (ui.follow || position < 0 || position >= entries.length - 1) {
      // A replay starts where this trajectory first has an observation. Setup before
      // that point remains available through manual event navigation.
      position = entries.findIndex(item => item.frame || root.RoboUsePlayback.frameForStep(frames, item.step));
      if (position < 0) position = 0;
    }
    if (!entries[position] || !selectPlaybackEntry(entries[position])) return;
    ui.playing = setInterval(() => {
      // Slow image transfers must finish before another frame replaces them.
      if (root.RoboUseScene && !root.RoboUseScene.isReady()) return;
      const next = entries[++position];
      if (!next || !selectPlaybackEntry(next)) {
        stopPlayback();
        render();
      }
    }, 1000);
    render();
  });
  byId('framework-follow').addEventListener('click', () => {
    stopPlayback();
    ui.follow = true;
    ui.stepId = null;
    ui.cycleIndex = null;
    ui.chosen = false;
    ui.positionSource = 'framework';
    byId('framework-dialog').close();
    render();
  });
  byId('framework-refresh').addEventListener('click', () => void refresh(true));
  document.addEventListener('rsi:scene-position', event => {
    // Initial scene rendering can precede the new run's record batch. update()
    // picks up that camera anchor once the matching timeline has been built.
    if (contextKey() !== ui.context) return;
    stopPlayback();
    ui.follow = event.detail.follow;
    ui.positionSource = ui.follow ? 'framework' : 'scene';
    ui.sceneFrame = event.detail.frame;
    ui.stepId = ui.follow ? null : root.RoboUsePlayback.stepForFrame(ui.timeline, ui.sceneFrame)?.id || null;
    ui.cycleIndex = ui.follow ? null : cycleFor(currentStep());
    ui.chosen = false;
    byId('framework-dialog').close();
    render();
  });
  document.addEventListener('rsi:records-updated', update);
  setInterval(() => {
    if (!state.paused && !document.hidden) void refresh();
  }, 15000);
  setInterval(() => {
    if (ui.follow && !document.hidden) render();
  }, 500);
  update();
  render();
})(globalThis);
