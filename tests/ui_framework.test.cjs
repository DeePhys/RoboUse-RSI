const test = require('node:test');
const assert = require('node:assert/strict');
require('../openrsi/ui/static/ui4/role-content.js');
const {
  projectFramework: project,
  projectTimeline,
  projectFlow,
  projectCycles,
  activeModules,
  moduleState,
  describeIO,
  ioFields,
  summarizeIO
} = require('../openrsi/ui/static/framework.js');

const event = (sequence, kind, category, data, rest = {}) => ({
  run_id: 'a',
  episode_id: 'one',
  event_id: `e${sequence}`,
  sequence,
  event: kind,
  category,
  data,
  ...rest
});

test('only current activity lights modules; prior usage and configuration stay gray', () => {
  assert.equal(moduleState({
    state: 'enabled'
  }, false).active, false);
  assert.equal(moduleState({
    state: 'unknown'
  }, 'step').label, 'Current step');
  assert.equal(moduleState({
    id: 'execution',
    state: 'disabled'
  }, 'running').active, true);
  assert.equal(moduleState({
    id: 'learning',
    state: 'disabled'
  }, false, false, true).active, false);
  assert.equal(moduleState(null, false, true).label, 'Reading records');
});

const at = (sequence, kind, category, operation, id, second, data = {}) => event(sequence, kind, category, {
  operation,
  ...data
}, {
  operation_id: id,
  timestamp: `2026-11-22T01:00:${String(second).padStart(2, '0')}Z`
});

test('full-history projection keeps early role, simulator and model records beyond the default windows', () => {
  const events = {
    runtime: Array.from({
      length: 260
    }, (_, i) => event(i, 'memory.appended', 'runtime', {
      unit: i
    })),
    benchmark: Array.from({
      length: 260
    }, (_, i) => event(300 + i, 'robot.transition', 'benchmark', {
      next_observation: {
        step: i
      }
    })),
    llm: Array.from({
      length: 260
    }, (_, i) => event(600 + i, 'call.completed', 'llm', {
      operation: 'generate',
      output_ref: {
        risk: i
      }
    }, {
      operation_id: `model-${i}`,
      role: 'screen'
    })),
  };
  const recent = project({
    events
  });
  assert.equal(recent.context.length, 200);
  assert.equal(recent.execution.length, 200);
  assert.equal(recent.evaluation.length, 200);
  const full = project({
    events,
    limit: Infinity
  });
  assert.equal(full.context.length, 260);
  assert.equal(full.execution.length, 260);
  assert.equal(full.evaluation.length, 260);
  const timeline = projectTimeline(full);
  assert.equal(timeline.length, 780);
  assert.equal(timeline[0].source, events.runtime[0]);
  assert.ok(timeline.some(step => step.source === events.llm[0]));
});

test('raw model calls retain original lifecycle, I/O and roles when absent from the dialogue window', () => {
  const start = {
    ...at(0, 'call.started', 'llm', 'generate', 'early', 1, {
      input_ref: 'saved prompt'
    }),
    role: 'screen'
  };
  const done = {
    ...at(3, 'call.completed', 'llm', 'generate', 'early', 4, {
      output_ref: {
        risk: 2
      }
    }),
    role: 'screen'
  };
  const projected = project({
    events: {
      llm: [done, start]
    },
    limit: Infinity
  });
  assert.equal(projected.evaluation.length, 1);
  assert.equal(projected.evaluation[0].input, 'saved prompt');
  assert.deepEqual(projected.evaluation[0].output, {
    risk: 2
  });
  const timeline = projectTimeline(projected);
  assert.deepEqual(timeline.map(step => step.sequence), [0, 3]);
  assert.deepEqual(timeline.map(step => step.phase), ['start', 'end']);
  assert.equal(timeline[0].source, start);
  assert.equal(timeline[1].source, done);
  assert.equal(timeline[0].snapshot.output, undefined);
  assert.deepEqual(timeline[1].snapshot.output, {
    risk: 2
  });
});

test('raw action contracts use the same execution classification as rich planner interactions', () => {
  const request = {
    tool_choice: {
      name: 'act'
    },
    tools: [{
      name: 'act'
    }]
  };
  const start = {
    ...at(1, 'call.started', 'llm', 'generate', 'action-model', 1, {
      input_ref: request
    }),
    role: 'planner'
  };
  const projected = project({
    events: {
      llm: [start]
    }
  });
  assert.equal(projected.orchestration.length, 0);
  assert.equal(projected.execution.length, 1);
  assert.equal(projected.execution[0].status, 'Running');
  assert.equal(projected.execution[0].input, request);
  assert.equal(projectTimeline(projected)[0].stageId, 'infer');
  const failed = {
    ...at(2, 'call.failed', 'llm', 'generate', 'action-model', 2, {
      error: 'Unavailable',
      output_ref: 'invalid'
    }),
    role: 'planner'
  };
  const failure = project({
    events: {
      llm: [start, failed]
    }
  }).execution[0];
  assert.equal(failure.status, 'Failed');
  assert.equal(failure.output, undefined);
  assert.equal(failure.error, 'Unavailable');
});

test('richer model interactions replace raw fallbacks by scoped operation or source identity', () => {
  const start = {
    ...at(1, 'call.started', 'llm', 'generate', 'model', 1, {
      input_ref: 'raw prompt'
    }),
    role: 'screen'
  };
  const end = {
    ...at(2, 'call.completed', 'llm', 'generate', 'model', 2, {
      output_ref: 'raw reply'
    }),
    role: 'screen'
  };
  const rich = {
    ...start,
    event_id: 'dialogue',
    interaction: {
      status: 'Returned',
      input: 'rendered prompt',
      output: 'rendered reply',
      sources: [start, end],
    }
  };
  const raw = {
    llm: [start, end]
  };
  const initial = projectTimeline(project({
    events: raw
  }));
  const replaced = project({
    events: raw,
    dialogues: [rich]
  });
  assert.equal(replaced.evaluation.length, 1);
  assert.equal(replaced.evaluation[0].input, 'rendered prompt');
  assert.equal(replaced.evaluation[0].output, 'rendered reply');
  assert.deepEqual(projectTimeline(replaced).map(step => step.id), initial.map(step => step.id));
  const sourceOnly = {
    ...rich,
    operation_id: undefined,
    interaction: {
      ...rich.interaction,
      sources: [start, end].map(source => ({
        ...source,
        operation_id: undefined
      }))
    }
  };
  assert.equal(project({
    events: raw,
    dialogues: [sourceOnly]
  }).evaluation.length, 1);
  const otherEpisode = {
    ...rich,
    episode_id: 'two',
    interaction: {
      ...rich.interaction,
      sources: []
    }
  };
  assert.equal(project({
    events: raw,
    dialogues: [otherEpisode]
  }).evaluation.length, 2);
  const otherRun = {
    ...rich,
    run_id: 'b',
    interaction: {
      ...rich.interaction,
      sources: []
    }
  };
  assert.equal(project({
    events: raw,
    dialogues: [otherRun]
  }).evaluation.length, 2);
});

test('replays actual occurrence order, splits calls, and never leaks future output at the start', () => {
  const start = at(1, 'call.started', 'runtime', 'memory.read', 'memory', 1, {
    input_ref: 'query'
  });
  const policy = at(2, 'call.started', 'policy', 'predict_actions', 'policy', 2);
  const returned = at(3, 'call.completed', 'runtime', 'memory.read', 'memory', 3, {
    output_ref: 'future memory'
  });
  const timeline = projectTimeline(project({
    events: {
      runtime: [returned, start],
      policy: [policy]
    }
  }));
  assert.deepEqual(timeline.map(step => step.moduleId), ['context', 'execution', 'context']);
  assert.deepEqual(timeline.map(step => step.phase), ['start', 'start', 'end']);
  assert.equal(timeline[0].snapshot.output, undefined);
  assert.equal(timeline[0].snapshot.status, 'Running');
  assert.equal(timeline[2].snapshot.output, 'future memory');
  assert.equal(timeline[0].snapshot.sources.length, 1);
  for (const step of timeline) assert.deepEqual([...activeModules(timeline, {
    follow: false,
    stepId: step.id
  }).keys()], [step.moduleId]);
});

test('live overlap requires explicit starts; stopped runs show their latest recorded step', () => {
  const memory = at(1, 'call.started', 'runtime', 'memory.read', 'memory', 1);
  const policy = at(2, 'call.started', 'policy', 'predict_actions', 'policy', 2);
  const done = at(3, 'call.completed', 'runtime', 'memory.read', 'memory', 3);
  const live = rows => projectTimeline(project({
    events: {
      runtime: rows,
      policy: [policy]
    }
  }));
  assert.deepEqual([...activeModules(live([memory]), {
    execution: 'running'
  }).keys()], ['context', 'execution']);
  assert.deepEqual([...activeModules(live([memory, done]), {
    execution: 'running'
  }).keys()], ['execution']);
  assert.deepEqual([...activeModules(live([memory]), {
    execution: 'completed'
  })], [
    ['execution', 'latest-step']
  ]);
  assert.deepEqual([...activeModules(live([memory, done]), {
    execution: 'interrupted'
  })], [
    ['context', 'latest-step']
  ]);
  assert.equal(activeModules(live([memory]), {
    execution: 'running',
    episodes: {
      one: 'completed'
    }
  }).size, 0);
  assert.equal(activeModules(projectTimeline(project({
    events: {
      runtime: [done]
    }
  })), {
    execution: 'running'
  }).size, 0);
});

test('instant records pulse only at their recorded time and never on old-history load', () => {
  const context = at(1, 'context_window', 'runtime', '', 'context', 1, {
    record: {
      turn: 1
    }
  });
  const timeline = projectTimeline(project({
    events: {
      runtime: [context]
    }
  }));
  const now = Date.parse(context.timestamp);
  assert.deepEqual([...activeModules(timeline, {
    execution: 'running',
    now: now + 10
  }).keys()], ['context']);
  assert.equal(activeModules(timeline, {
    execution: 'running',
    now: now + 2000
  }).size, 0);
  assert.deepEqual([...activeModules(timeline, {
    execution: 'completed',
    now
  })], [
    ['context', 'latest-step']
  ]);
});

test('fast calls arriving complete are visible without becoming running or replaying initial history', () => {
  const start = at(1, 'call.started', 'benchmark', 'execute', 'robot', 1);
  const end = at(2, 'call.completed', 'benchmark', 'execute', 'robot', 2);
  const timeline = projectTimeline(project({
    events: {
      benchmark: [start, end]
    }
  }));
  const now = Date.parse(end.timestamp) + 10000;
  const arrival = {
    id: timeline.at(-1).id,
    at: now
  };
  assert.equal(activeModules(timeline, {
    execution: 'running',
    now
  }).size, 0);
  assert.deepEqual([...activeModules(timeline, {
    execution: 'running',
    now,
    latestReceived: arrival
  })], [
    ['execution', 'returned']
  ]);
  assert.equal(moduleState(null, 'returned').label, 'Just returned');
  assert.equal(activeModules(timeline, {
    execution: 'running',
    now: now + 2600,
    latestReceived: arrival
  }).size, 0);
  assert.equal(activeModules(timeline, {
    execution: 'running',
    episodes: {
      one: 'completed'
    },
    now,
    latestReceived: arrival
  }).size, 0);
  const policy = at(3, 'call.started', 'policy', 'predict_actions', 'model', 3);
  const withPending = projectTimeline(project({
    events: {
      benchmark: [start, end],
      policy: [policy]
    }
  }));
  assert.deepEqual([...activeModules(withPending, {
    execution: 'running',
    now,
    latestReceived: arrival
  })], [
    ['execution', 'running']
  ]);
  const failed = projectTimeline(project({
    events: {
      benchmark: [start, {
        ...end,
        event: 'call.failed',
        data: {
          operation: 'execute',
          error: 'Unavailable'
        }
      }]
    }
  }));
  assert.deepEqual([...activeModules(failed, {
    execution: 'running',
    now,
    latestReceived: arrival
  })], [
    ['execution', 'failed']
  ]);
});

test('partial history highlights the loaded record without claiming a live operation', () => {
  const memory = at(1, 'call.started', 'runtime', 'memory.read', 'memory', 1);
  const timeline = projectTimeline(project({
    events: {
      runtime: [memory]
    }
  }));
  assert.deepEqual([...activeModules(timeline, {
    execution: 'running',
    loading: true
  })], [
    ['context', 'loaded-step']
  ]);
  assert.equal(moduleState(null, 'loaded-step').label, 'Latest loaded step');
  assert.equal(moduleState(null, 'latest-step').label, 'Latest recorded step');
  assert.equal(activeModules([], {
    execution: 'completed'
  }).size, 0);
  assert.equal(activeModules([], {
    loading: true
  }).size, 0);
});

test('timestamp order survives out-of-order batches and sequence resets between trajectories', () => {
  const first = at(99, 'context_window', 'runtime', '', 'a', 1);
  const second = {
    ...at(1, 'context_window', 'runtime', '', 'b', 2),
    episode_id: 'two'
  };
  const tied = {
    ...at(2, 'context_window', 'runtime', '', 'c', 2),
    episode_id: 'two'
  };
  const timeline = rows => projectTimeline(project({
    events: {
      runtime: rows
    }
  }));
  assert.deepEqual(timeline([tied, second, first]).map(step => step.sequence), [99, 1, 2]);
  assert.deepEqual(timeline([first, second, tied]).map(step => step.id), timeline([tied, first, second]).map(step => step.id));
});

test('simulator sources produce distinct execution steps without duplicate source events', () => {
  const start = at(1, 'call.started', 'benchmark', 'execute', 'robot', 1);
  const end = at(2, 'call.completed', 'benchmark', 'execute', 'robot', 2);
  const timeline = projectTimeline(project({
    events: {
      benchmark: [start, end]
    }
  }));
  assert.equal(timeline.length, 2);
  assert.deepEqual(timeline.map(step => step.moduleId), ['execution', 'execution']);
  const modelStart = at(3, 'call.started', 'llm', 'next', 'model', 3);
  const modelEnd = at(4, 'call.completed', 'llm', 'next', 'model', 4);
  const later = at(5, 'call.started', 'llm', 'next', 'next-model', 5);
  const model = {
    ...modelStart,
    role: 'planner',
    interaction: {
      status: 'Returned',
      input: 'prompt',
      output: 'reply',
      sources: [modelStart, modelEnd, later]
    }
  };
  assert.deepEqual(projectTimeline(project({
    dialogues: [model]
  })).map(step => step.sequence), [3, 4]);
});

test('RoboICL windows remain recorded context, without reconstructed requests', () => {
  const record = {
    turn: 26,
    retained_chunks: 7,
    omitted_chunks: 18
  };
  const row = event(1, 'context_window', 'runtime', {
    record
  });
  const result = project({
    events: {
      runtime: [row]
    }
  });
  assert.equal(result.context.length, 1);
  assert.equal(result.context[0].output, record);
  assert.equal(result.context[0].input, undefined);
  assert.equal(result.learning.length, 0);
});

test('policy calls light execution but do not manufacture robot observations', () => {
  const start = event(1, 'call.started', 'policy', {
    operation: 'predict_actions',
    input_ref: {
      instruction: 'grasp'
    }
  }, {
    operation_id: 'p'
  });
  const done = event(2, 'call.completed', 'policy', {
    operation: 'predict_actions',
    output_ref: null
  }, {
    operation_id: 'p'
  });
  const result = project({
    events: {
      policy: [{
        ...done,
        policyCall: {
          sources: [start, done]
        }
      }]
    }
  });
  assert.equal(result.execution.length, 1);
  assert.equal(result.execution[0].input.instruction, 'grasp');
  assert.equal(result.execution[0].output, null);
  assert.equal(result.environment, undefined);
});

test('environment calls pair by run and trajectory and never expose failed output', () => {
  const start = event(1, 'call.started', 'benchmark', {
    operation: 'observe',
    input_ref: 0
  }, {
    operation_id: 'same'
  });
  const failed = event(3, 'call.failed', 'benchmark', {
    operation: 'observe',
    output_ref: 'invalid',
    error_type: 'TimeoutError',
    error: 'offline'
  }, {
    operation_id: 'same'
  });
  const other = event(2, 'call.completed', 'benchmark', {
    operation: 'observe',
    output_ref: false
  }, {
    operation_id: 'same',
    episode_id: 'two'
  });
  const result = project({
    events: {
      benchmark: [other, failed, start, failed]
    }
  }).execution;
  assert.equal(result.length, 2);
  assert.equal(result.find(row => row.episode_id === 'two').output, false);
  const failedRow = result.find(row => row.episode_id === 'one');
  assert.equal(failedRow.input, 0);
  assert.equal(failedRow.output, undefined);
  assert.equal(failedRow.status, 'Failed');
  assert.equal(failedRow.error, 'TimeoutError: offline');
});

test('explicit executor model calls appear in execution while generic model calls stay unclassified', () => {
  const model = role => ({
    ...event(1, 'call.started', 'llm', {}, {
      role
    }),
    interaction: {
      input: 'code',
      output: 'feedback',
      status: 'Returned'
    }
  });
  assert.equal(project({
    dialogues: [model('executor')]
  }).execution.length, 1);
  assert.equal(project({
    dialogues: [model('generic')]
  }).execution.length, 0);
  const first = {
    ...model('executor'),
    operation_id: 'shared-native-session'
  };
  const second = {
    ...first,
    event_id: 'second-model-turn',
    sequence: 2
  };
  assert.equal(project({
    dialogues: [first, second]
  }).execution.length, 2);
});

test('RoboICL action contract maps planner-tagged GPT calls to policy execution before output arrives', () => {
  const start = at(1, 'call.started', 'llm', 'generate', 'roboicl', 1);
  const request = {
    tools: [{
      type: 'function',
      name: 'act'
    }],
    tool_choice: {
      type: 'function',
      name: 'act'
    }
  };
  const model = {
    ...start,
    role: 'planner',
    interaction: {
      input: request,
      output: null,
      status: 'Awaiting response',
      sources: [start]
    }
  };
  const projected = project({
    dialogues: [model]
  });
  assert.equal(projected.orchestration.length, 0);
  assert.equal(projected.execution.length, 1);
  assert.equal(projected.execution[0].input, request);
  assert.equal(projected.execution[0].output, undefined);
  assert.deepEqual([...activeModules(projectTimeline(projected), {
    execution: 'running'
  }).keys()], ['execution']);
  const output = {
    output: [{
      type: 'function_call',
      name: 'act',
      arguments: '{"actions":[[0,1]]}'
    }]
  };
  const returned = {
    ...model,
    interaction: {
      status: 'Returned',
      output
    }
  };
  assert.equal(project({
    dialogues: [returned]
  }).execution[0].output, output);
  assert.equal(project({
    dialogues: [returned]
  }).orchestration.length, 0);
  // A judgment may discuss or quote actions without becoming the policy.
  assert.equal(project({
    dialogues: [{
      ...returned,
      role: 'judge'
    }]
  }).evaluation.length, 1);
  assert.equal(project({
    dialogues: [{
      ...returned,
      role: 'judge'
    }]
  }).execution.length, 0);
  const planner = {
    ...model,
    interaction: {
      input: 'Plan subgoals',
      output: 'Then verify',
      status: 'Returned'
    }
  };
  assert.equal(project({
    dialogues: [planner]
  }).orchestration.length, 1);
});

test('merged execution retains simulator calls, receipts and code feedback as distinct stages', () => {
  const start = at(1, 'call.started', 'benchmark', 'execute', 'robot', 1, {
    input_ref: {
      action: [0, 1]
    }
  });
  const end = at(2, 'call.completed', 'benchmark', 'execute', 'robot', 2, {
    output_ref: {
      executed_steps: 1
    }
  });
  const receipt = at(3, 'tool_results', 'runtime', '', 'feedback', 3, {
    record: {
      executed_steps: 1,
      executed_step_interval: [0, 1],
      call_id: 'act-one'
    }
  });
  const genericFeedback = at(4, 'tool_results', 'runtime', '', 'generic', 4, {
    record: {
      stdout: 'A computed number'
    }
  });
  const result = project({
    events: {
      benchmark: [start, end],
      runtime: [receipt, genericFeedback]
    }
  });
  assert.equal(result.execution.length, 3);
  assert.equal(result.execution.filter(row => row.executionKind === 'environment').length, 2);
  assert.equal(result.execution[0].input.action[1], 1);
  assert.equal(result.execution[1].output.executed_steps, 1);
  assert.equal(result.execution[2].output.record.stdout, 'A computed number');
  assert.deepEqual(projectTimeline(result).map(step => step.stageId), ['act', 'act', 'feedback', 'code']);
  assert.deepEqual(projectTimeline(result).slice(0, 3).map(step => step.moduleId), ['execution', 'execution', 'execution']);
});

test('I/O distinguishes missing request data from result-only execution receipts', () => {
  const completed = at(1, 'call.completed', 'benchmark', 'execute', 'execute', 1, {
    output_ref: {
      executed_steps: 1
    }
  });
  const receipt = at(2, 'tool_results', 'runtime', '', 'receipt', 2, {
    record: {
      call_id: 'act-one',
      executed_steps: 1,
      executed_step_interval: [0, 1]
    },
  });
  const rows = project({
    events: {
      benchmark: [completed],
      runtime: [receipt]
    }
  }).execution;
  const missing = describeIO(rows[0], 'execution');
  assert.deepEqual(missing.sections.map(section => section.label), ['Action input', 'Execution result']);
  assert.equal(missing.sections[0].value, undefined);
  assert.equal(missing.sections[0].empty, 'Input was not saved for this call.');
  assert.equal(missing.sections[0].role, 'Environment');
  const feedback = describeIO(rows[1], 'execution');
  assert.deepEqual(feedback.sections.map(section => [section.kind, section.label]), [
    ['input', 'Tool input'],
    ['output', 'Execution feedback']
  ]);
  assert.equal(feedback.sections[0].value, undefined);
  assert.equal(feedback.sections[0].role, 'Not recorded');
  assert.equal(feedback.sections[0].direction, 'To');
  assert.match(feedback.sections[0].empty, /No action request was saved/);
  assert.equal(feedback.sections[1].value.executed_steps, 1);
  assert.equal(feedback.sections[1].role, 'Environment');
  assert.equal(feedback.sections[1].direction, 'From');
  assert.match(feedback.note, /feedback only.*separate record/i);
  const context = project({
    events: {
      runtime: [event(3, 'context_window', 'runtime', {
        record: {
          retained_chunks: 7
        }
      })]
    }
  }).context[0];
  const contextInput = describeIO(context, 'context').sections[0];
  assert.equal(contextInput.kind, 'input');
  assert.equal(contextInput.value, undefined);
  assert.equal(contextInput.role, 'Not recorded');
  assert.match(describeIO(context, 'context').note, /only/);
});

test('I/O boundaries preserve recorded actors without inventing result-only recipients', () => {
  const model = {
    sourceLabel: 'LLM interaction',
    input: {
      messages: []
    },
    output: {
      text: 'Saved proposal'
    },
    event: {
      event: 'call.completed',
      category: 'llm',
      role: 'executor',
      interaction: {
        role: 'planner'
      }
    },
  };
  assert.deepEqual(describeIO(model, 'execution').sections.map(({
    kind,
    direction,
    role
  }) => ({
    kind,
    direction,
    role
  })), [{
    kind: 'input',
    direction: 'To',
    role: 'Planner'
  }, {
    kind: 'output',
    direction: 'From',
    role: 'Planner'
  }, ]);
  const environment = {
    ...model,
    sourceLabel: 'Environment call',
    executionKind: 'environment'
  };
  assert.deepEqual(describeIO(environment, 'execution').sections.map(section => section.role), ['Environment', 'Environment']);
  const policy = {
    sourceLabel: 'Policy call',
    input: {},
    output: 0,
    event: {
      event: 'call.completed',
      category: 'policy'
    }
  };
  assert.deepEqual(describeIO(policy, 'execution').sections.map(section => section.role), ['Policy', 'Policy']);
  const observation = {
    sourceLabel: 'Environment record',
    executionKind: 'environment',
    output: {
      step: 0
    },
    event: {
      event: 'observation.received',
      category: 'benchmark',
      role: 'planner'
    },
  };
  const [input, output] = describeIO(observation, 'execution').sections;
  assert.equal(input.role, 'Not recorded');
  assert.equal(input.value, undefined);
  assert.equal(input.empty, 'No separate request was saved with this observation.');
  assert.equal(output.role, 'Environment');
  assert.deepEqual(output.value, {
    step: 0
  });
});

test('I/O names each recorded boundary without dropping false or zero', () => {
  const calls = [
    ['benchmark', 'execute', 0, 0, ['Action input', 'Execution result']],
    ['benchmark', 'observe', {}, {
        step: 0
      },
      ['Observation request', 'Observation']
    ],
    ['benchmark', 'episode_done', null, false, ['Status request', 'Environment status']],
    ['policy', 'predict_actions', {
      observation: 0
    }, 0, ['Policy input', 'Policy output']],
  ];
  for (const [category, operation, input, output, labels] of calls) {
    const start = at(1, 'call.started', category, operation, 'call', 1, {
      input_ref: input
    });
    const end = at(2, 'call.completed', category, operation, 'call', 2, {
      output_ref: output
    });
    const row = project({
      events: {
        [category]: [start, end]
      }
    }).execution[0];
    const description = describeIO(row, 'execution');
    assert.deepEqual(description.sections.map(section => section.label), labels);
    assert.deepEqual(description.sections[0].value, input);
    assert.deepEqual(description.sections[1].value, output);
    assert.equal(description.sections[1].empty, undefined);
    assert.equal(description.sections[0].empty, input === null || operation === 'observe' ? 'No arguments' : undefined);
  }
});

test('returned null values differ from missing and pending execution results', () => {
  const start = at(1, 'call.started', 'benchmark', 'execute', 'action', 1, {
    input_ref: {
      action: [0]
    }
  });
  const end = at(2, 'call.completed', 'benchmark', 'execute', 'action', 2, {
    output_ref: null
  });
  const timeline = projectTimeline(project({
    events: {
      benchmark: [start, end]
    }
  }));
  const pending = describeIO(timeline[0].snapshot, 'execution').sections[1];
  const returned = describeIO(timeline[1].snapshot, 'execution').sections[1];
  assert.match(pending.empty, /Awaiting response/);
  assert.equal(returned.empty, undefined);
  assert.equal(returned.value, null);
  assert.equal(returned.summary, 'Returned without a value (null)');
});

test('model I/O retains message roles and hides future responses at the start', () => {
  const input = {
    tool_choice: {
      name: 'act'
    },
    input: [{
      role: 'system',
      content: 'Follow the recorded task.'
    }, {
      role: 'user',
      content: 'Fold the cloth.'
    }, {
      role: 'tool',
      content: 'Prior execution feedback.'
    }, ]
  };
  const output = {
    output: [{
      role: 'assistant',
      content: 'Proposed action.'
    }]
  };
  const start = {
    ...at(1, 'call.started', 'llm', 'generate', 'model', 1, {
      input_ref: input
    }),
    role: 'planner'
  };
  const end = {
    ...at(2, 'call.completed', 'llm', 'generate', 'model', 2, {
      output_ref: output
    }),
    role: 'planner'
  };
  const timeline = projectTimeline(project({
    events: {
      llm: [start, end]
    }
  }));
  const pending = describeIO(timeline[0].snapshot, 'execution');
  assert.deepEqual(pending.sections.map(section => section.label), ['Model input', 'Model output']);
  assert.deepEqual(pending.sections[0].value, input);
  assert.equal(pending.sections[1].value, undefined);
  assert.match(pending.sections[1].empty, /Awaiting response/);
  assert.doesNotMatch(JSON.stringify(pending), /Proposed action\./);
  const returned = describeIO(timeline[1].snapshot, 'execution');
  assert.deepEqual(returned.sections[1].value, output);
  assert.match(returned.sections[1].description, /proposed actions/);
  const failed = {
    ...timeline[1].snapshot,
    output: undefined,
    status: 'Failed',
    error: 'Model unavailable'
  };
  const failure = describeIO(failed, 'execution');
  assert.equal(failure.sections.at(-1).kind, 'error');
  assert.equal(failure.sections.at(-1).value, 'Model unavailable');
  assert.match(failure.sections[1].empty, /Call failed/);
});

test('observation details retain cameras, control step and robot state beside task text', () => {
  const observation = {
    instruction: 'Fold the clothes neatly.',
    step: 0,
    max_episode_steps: 60,
    images: {
      cam_head: {
        artifact_ref: 'head.jpg'
      },
      cam_left_wrist: {
        artifact_ref: 'left.jpg'
      },
      cam_right_wrist: {
        artifact_ref: 'right.jpg'
      }
    },
    state: {
      left_arm_joint_state: [0, 0.2, -0.3],
      right_ee_joint_state: [1]
    },
  };
  const direct = Object.fromEntries(ioFields(observation).map(field => [field.label, field.value]));
  assert.equal(direct['Control step'], '0');
  assert.equal(direct['Step budget'], '60');
  assert.equal(direct.Cameras, 'Head camera · Left wrist camera · Right wrist camera');
  assert.equal(direct['Left arm joints'], '0, 0.2, -0.3');
  assert.equal(direct['Right gripper'], '1');
  const nested = Object.fromEntries(ioFields({
    obs: observation
  }).map(field => [field.label, field.value]));
  assert.equal(nested.Task, observation.instruction);
  for (const key of Object.keys(direct)) assert.equal(nested[key], direct[key]);
});

test('action attachments expose saved dimensions without fabricating joint values', () => {
  const fields = ioFields({
    left_ee_pose: {
      artifact_ref: 'pose.npy',
      dtype: 'float64',
      shape: [7]
    }
  });
  assert.deepEqual(fields, [{
    label: 'Left end-effector pose',
    value: 'Saved float64 · shape 7'
  }]);
  assert.doesNotMatch(JSON.stringify(fields), /pose\.npy|0, 0|executed/i);
});

test('small planner results show only recorded counters and preserve false and zero', () => {
  const fields = value => Object.fromEntries(ioFields(value).map(field => [field.label, field.value]));
  assert.deepEqual(fields({
    turns: 6,
    step: 60
  }), {
    'Model turns': '6',
    'Control step': '60'
  });
  assert.deepEqual(fields({
    step: 0,
    success: false,
    score: 0
  }), {
    'Control step': '0',
    'Success': 'false',
    'Score': '0'
  });
});

test('model context separates prompt characters, token usage, saved images and message roles', () => {
  const fields = Object.fromEntries(ioFields({
    prompt: 'A'.repeat(1234),
    images: [{
      artifact_ref: 'one.jpg'
    }, {
      artifact_ref: 'two.jpg'
    }],
    input: [{
      role: 'system',
      content: 'Task rules'
    }, {
      role: 'user',
      content: 'Observation'
    }],
    model: 'saved-model',
    schema: {
      properties: {
        actions: {},
        execution_note: {}
      }
    },
    usage: {
      input_tokens: 321,
      output_tokens: 87,
      total_tokens: 408,
      input_tokens_details: {
        cached_tokens: 200
      },
      output_tokens_details: {
        reasoning_tokens: 60
      },
    },
  }).map(field => [field.label, field.value]));
  assert.equal(fields['Prompt length'], '1,234 characters');
  assert.equal(fields.Images, '2 saved images');
  assert.equal(fields.Messages, '2 saved messages · system: 1 · user: 1');
  assert.equal(fields['Response fields'], 'actions · execution_note');
  assert.doesNotMatch(fields['Prompt length'], /token/i);
  assert.equal(fields['Input tokens'], '321');
  assert.equal(fields['Output tokens'], '87');
  assert.equal(fields['Total tokens'], '408');
  assert.equal(fields['Cached input tokens'], '200');
  assert.equal(fields['Reasoning tokens'], '60');
});

test('observation summaries retain task and frame context without inline joint arrays', () => {
  const summary = summarizeIO({
    kind: 'output',
    value: {
      instruction: 'Fold the clothes neatly.',
      step: 0,
      max_episode_steps: 60,
      images: {
        cam_head: {},
        cam_left_wrist: {},
        cam_right_wrist: {}
      },
      state: {
        left_arm_joint_state: [0.1, -0.2, 0.3],
        right_ee_joint_state: [1]
      },
    }
  }, {
    sourceLabel: 'Environment call'
  });
  assert.deepEqual(summary, {
    text: 'Fold the clothes neatly.',
    context: 'Step 0 / 60 · 3 cameras · Robot state recorded',
  });
  assert.doesNotMatch(JSON.stringify(summary), /0\.1|0\.2|joint_state|cam_head/);
});

test('summaries preserve zero, false, absent input and pending output boundaries', () => {
  assert.deepEqual(summarizeIO({
    kind: 'output',
    value: 0
  }, {}), {
    text: '0',
    context: ''
  });
  assert.deepEqual(summarizeIO({
    kind: 'output',
    value: false
  }, {}), {
    text: 'false',
    context: ''
  });
  const missing = summarizeIO({
    kind: 'input',
    empty: 'Input was not saved for this call.'
  }, {});
  assert.equal(missing.text, 'Input was not saved for this call.');
  const pending = summarizeIO({
    kind: 'output',
    empty: 'Awaiting response…',
    value: {
      actions: [
        [1, 2]
      ]
    }
  }, {
    sourceLabel: 'LLM interaction'
  });
  assert.deepEqual(pending, {
    text: 'Awaiting response…',
    context: ''
  });
  assert.doesNotMatch(JSON.stringify(pending), /proposed|executed|actions/);
});

test('summary keeps model action proposals separate from recorded execution receipts', () => {
  const proposal = summarizeIO({
    kind: 'output',
    value: {
      output: [{
        type: 'function_call',
        name: 'act',
        arguments: '{"actions":[[0.1,0.2],[0.3,0.4]]}',
      }]
    }
  }, {
    sourceLabel: 'LLM interaction'
  });
  assert.equal(proposal.text, '2 proposed actions · act');
  assert.equal(proposal.context, 'Model proposal; execution is recorded separately');
  assert.doesNotMatch(proposal.text, /executed|completed/);
  const receipt = {
    sourceLabel: 'Environment execution receipt',
    output: {
      executed_steps: 0,
      dispatched_steps: 2,
      unexecuted_steps: 2,
      executed_step_interval: [0, 0]
    },
    event: {
      event: 'tool_results'
    },
  };
  const sections = describeIO(receipt, 'execution').sections;
  assert.equal(sections.length, 2);
  assert.equal(sections[0].value, undefined);
  assert.equal(sections[0].role, 'Not recorded');
  const result = summarizeIO(sections[1], receipt);
  assert.equal(result.text, '0 executed steps · 2 dispatched · Step interval 0–0 · 2 unexecuted');
  assert.equal(result.context, '');
});

test('finalize summary does not add success or progress beyond saved counters', () => {
  const row = {
    event: {
      data: {
        operation: 'finalize'
      }
    }
  };
  assert.deepEqual(summarizeIO({
    kind: 'output',
    value: {
      turns: 6,
      step: 60
    }
  }, row), {
    text: '6 model turns · Final control step 60',
    context: '',
  });
  assert.deepEqual(summarizeIO({
    kind: 'output',
    value: {
      step: 0
    }
  }, row), {
    text: 'Final control step 0',
    context: '',
  });
});

test('RoboICL service boundaries coordinate actions without claiming another inference', () => {
  const start = {
    ...at(1, 'call.started', 'runtime', 'get_action', 'policy-service', 1, {
      input_ref: {}
    }),
    role: 'policy'
  };
  const end = {
    ...at(2, 'call.completed', 'runtime', 'get_action', 'policy-service', 2, {
      output_ref: {
        actions: [
          [0, 1]
        ]
      }
    }),
    role: 'policy'
  };
  const result = project({
    events: {
      runtime: [start, end],
      policy: []
    }
  });
  assert.equal(result.execution.length, 0);
  assert.deepEqual(result.orchestration[0].output.actions, [
    [0, 1]
  ]);
  assert.equal(result.orchestration[0].sourceLabel, 'Policy service call');
  assert.deepEqual(projectTimeline(result).map(step => step.stageId), ['request', 'handoff']);
  const finish = {
    ...at(3, 'call.completed', 'runtime', 'finalize', 'finish', 3, {
      output_ref: {
        turns: 26
      }
    }),
    role: 'policy'
  };
  const withFinish = project({
    events: {
      runtime: [start, end, finish]
    }
  });
  assert.equal(withFinish.execution.length, 0);
  assert.equal(withFinish.orchestration.at(-1).title, 'Finish policy session');
  const failed = {
    ...end,
    event: 'call.failed',
    data: {
      operation: 'get_action',
      error: 'Unavailable'
    }
  };
  const failure = projectTimeline(project({
    events: {
      runtime: [start, failed]
    }
  })).at(-1);
  assert.equal(failure.stageId, 'request-error');
  assert.equal(failure.snapshot.output, undefined);
});

test('nested RoboICL stages expose actual context and model work instead of lighting the wrapper throughout', () => {
  const service = {
    ...at(1, 'call.started', 'runtime', 'get_action', 'request', 1),
    role: 'policy'
  };
  const context = at(2, 'context_window', 'runtime', '', 'context', 2, {
    record: {
      turn: 26
    }
  });
  const modelStart = at(3, 'call.started', 'llm', 'generate', 'model', 3);
  const model = {
    ...modelStart,
    role: 'planner',
    interaction: {
      input: {
        tool_choice: {
          name: 'act'
        }
      },
      status: 'Awaiting response',
      sources: [modelStart]
    }
  };
  const timeline = projectTimeline(project({
    events: {
      runtime: [service, context]
    },
    dialogues: [model]
  }));
  assert.deepEqual(timeline.map(step => `${step.moduleId}:${step.stageId}`), ['orchestration:request', 'context:assemble', 'execution:infer']);
  assert.deepEqual([...activeModules(timeline, {
    execution: 'running'
  }).keys()], ['execution']);
  assert.equal(projectCycles(timeline)[0].turn, 26);
  assert.deepEqual(projectFlow(timeline).map(stage => stage.moduleId), ['orchestration', 'context', 'execution']);
});

test('initialization joins the first decision cycle without crossing later decisions or episodes', () => {
  const setup = {
    id: 'setup',
    episode_id: 'one',
    row: {
      event: {
        event: 'episode.started',
        data: {}
      }
    }
  };
  const request = {
    id: 'request',
    episode_id: 'one',
    phase: 'start',
    row: {
      coordination: true,
      event: {
        data: {}
      }
    }
  };
  const context = {
    id: 'context',
    episode_id: 'one',
    row: {
      event: {
        event: 'context_window',
        data: {
          record: {
            turn: 1
          }
        }
      }
    }
  };
  const act = {
    id: 'act',
    episode_id: 'one',
    row: {
      event: {
        data: {}
      }
    }
  };
  const second = {
    ...request,
    id: 'second'
  };
  const otherSetup = {
    ...setup,
    id: 'other-setup',
    episode_id: 'two'
  };
  const otherRequest = {
    ...request,
    id: 'other-request',
    episode_id: 'two'
  };
  const cycles = projectCycles([setup, request, context, act, second, otherSetup, otherRequest]);
  assert.deepEqual(cycles.map(({
    start,
    end,
    episode_id,
    decision
  }) => [start, end, episode_id, decision]), [
    [0, 3, 'one', true],
    [4, 4, 'one', true],
    [5, 6, 'two', true],
  ]);
  assert.equal(cycles[0].turn, 1);
  assert.equal(projectCycles([setup])[0].decision, false);
});

test('scene evidence stays in execution while actual policy history updates remain context', () => {
  const observe = at(1, 'call.completed', 'benchmark', 'observe', 'camera', 1, {
    output_ref: {
      image: 'saved'
    }
  });
  const update = {
    ...at(2, 'call.started', 'runtime', 'update_obs', 'update', 2),
    role: 'policy'
  };
  const saved = at(3, 'observation.received', 'benchmark', '', 'archive', 3, {
    source: 'observations.jsonl',
    record: {
      step: 1
    }
  });
  const end = {
    ...at(4, 'call.completed', 'runtime', 'update_obs', 'update', 4),
    role: 'policy'
  };
  const timeline = projectTimeline(project({
    events: {
      benchmark: [observe, saved],
      runtime: [update, end]
    }
  }));
  assert.deepEqual(timeline.map(step => step.moduleId), ['execution', 'context', 'execution', 'context']);
  assert.equal(timeline[0].stageLabel, 'Acquire observation');
  assert.equal(timeline[2].stageLabel, 'Record scene observation');
  assert.equal(timeline[2].source, saved);
  assert.equal(timeline[2].timestamp, saved.timestamp);
  assert.deepEqual(timeline[2].snapshot.output, {
    step: 1
  });
  const flow = projectFlow(timeline);
  assert.equal(flow.length, 4);
  assert.equal(flow[1].records, 1);
  assert.equal(flow[1].stageId, 'ingest');
  assert.equal(flow[3].stageId, 'ingest');
});

test('stage view folds repeated low-level loops, retains chronological last pass and never folds failed steps', () => {
  const steps = [];
  const pattern = [
    ['execution', 'act'],
    ['execution', 'observe'],
    ['context', 'ingest'],
    ['execution', 'status']
  ];
  for (let i = 0; i < 3; i++)
    for (const [moduleId, stageId] of pattern) {
      steps.push({
        id: steps.length,
        moduleId,
        stageId,
        stageLabel: stageId,
        episode_id: 'one',
        snapshot: {
          status: 'Returned'
        }
      });
    }
  const flow = projectFlow(steps);
  assert.equal(flow.length, 4);
  assert.deepEqual(flow.map(item => item.end), [8, 9, 10, 11]);
  assert.equal(flow[0].repeats, 3);
  assert.equal(flow[0].loopStart, 0);
  assert.equal(flow[0].loopEnd, 11);
  steps[4].snapshot.status = 'Failed';
  assert.equal(projectFlow(steps).length, 12);
  const episodeBoundary = steps.map((step, i) => ({
    ...step,
    episode_id: String(Math.floor(i / 4)),
    snapshot: {
      status: 'Returned'
    }
  }));
  assert.equal(projectFlow(episodeBoundary).length, 12);
  assert.equal(projectFlow([steps[4], steps[8]]).length, 2);
});

test('saved benchmark result is evaluation evidence, not a workflow or policy call', () => {
  const row = at(1, 'result.received', 'benchmark', '', 'result', 1, {
    native_result: {
      success: false,
      score: 20
    }
  });
  const result = project({
    events: {
      benchmark: [row]
    }
  });
  assert.equal(result.evaluation.length, 1);
  assert.deepEqual(result.evaluation[0].output, {
    success: false,
    score: 20
  });
  assert.equal(result.environment, undefined);
  assert.equal(result.execution.length, 0);
});

test('environment done checks retain boolean I/O in execution without implying verification', () => {
  const start = at(1, 'call.started', 'benchmark', 'episode_done', 'done', 1, {
    input_ref: null
  });
  const end = at(2, 'call.completed', 'benchmark', 'episode_done', 'done', 2, {
    output_ref: false
  });
  const result = at(3, 'call.completed', 'benchmark', 'result', 'result', 3, {
    output_ref: {
      success: true
    }
  });
  const streams = project({
    events: {
      benchmark: [start, end, result]
    }
  });
  assert.equal(streams.execution.length, 1);
  assert.equal(streams.execution[0].input, null);
  assert.equal(streams.execution[0].output, false);
  assert.equal(streams.evaluation.length, 1);
  assert.deepEqual(streams.evaluation[0].output, {
    success: true
  });
  const timeline = projectTimeline(streams);
  assert.deepEqual(timeline.map(step => [step.moduleId, step.stageId]), [
    ['execution', 'status'],
    ['execution', 'status'],
    ['evaluation', 'outcome'],
  ]);
  assert.equal(timeline[0].snapshot.output, undefined);
  assert.equal(timeline[1].snapshot.output, false);
  assert.deepEqual([...activeModules(timeline, {
    follow: false,
    stepId: timeline[1].id
  }).keys()], ['execution']);
});

test('bounds environment history without changing original event arrays', () => {
  const rows = Array.from({
    length: 230
  }, (_, i) => event(i, 'observation.received', 'benchmark', {
    record: {
      step: i
    }
  }));
  const result = project({
    events: {
      benchmark: rows
    }
  });
  assert.equal(result.execution.length, 200);
  assert.equal(result.execution[0].output.step, 30);
  assert.equal(rows.length, 230);
});


test('merged inference and simulator lifetimes keep execution lit until both return', () => {
  const modelStart = at(1, 'call.started', 'policy', 'predict_actions', 'model', 1);
  const robotStart = at(2, 'call.started', 'benchmark', 'execute', 'robot', 2);
  const modelEnd = at(3, 'call.completed', 'policy', 'predict_actions', 'model', 3);
  const robotEnd = at(4, 'call.completed', 'benchmark', 'execute', 'robot', 4);
  const timeline = (policy, benchmark) => projectTimeline(project({
    events: {
      policy,
      benchmark
    }
  }));
  const active = steps => [...activeModules(steps, {
    execution: 'running'
  })];
  assert.deepEqual(active(timeline([modelStart], [robotStart])), [
    ['execution', 'running']
  ]);
  assert.deepEqual(active(timeline([modelStart, modelEnd], [robotStart])), [
    ['execution', 'running']
  ]);
  assert.deepEqual(active(timeline([modelStart], [robotStart, robotEnd])), [
    ['execution', 'running']
  ]);
  assert.deepEqual(active(timeline([modelStart, modelEnd], [robotStart, robotEnd])), []);
});

test('dense environment history retains the model decision in the merged execution stream', () => {
  const policy = at(1, 'call.completed', 'policy', 'predict_actions', 'model', 1, {
    output_ref: {
      actions: [
        [1, 2]
      ]
    }
  });
  const benchmark = Array.from({
    length: 230
  }, (_, i) => event(i + 2, 'observation.received', 'benchmark', {
    record: {
      step: i
    }
  }));
  const result = project({
    events: {
      policy: [policy],
      benchmark
    }
  });
  assert.equal(result.execution.length, 201);
  assert.equal(result.execution.filter(row => row.sourceLabel === 'Policy call').length, 1);
  assert.equal(result.execution.filter(row => row.executionKind === 'environment').length, 200);
  assert.equal(Object.keys(result).length, 5);
});
