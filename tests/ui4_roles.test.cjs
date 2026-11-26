const test = require('node:test');
const assert = require('node:assert/strict');
const {
  projectRoleCalls: project
} = require('../openrsi/ui/static/ui4/role-content.js');

const row = (sequence, event, data = {}, rest = {}) => ({
  run_id: 'run-a',
  episode_id: 'episode-a',
  category: 'runtime',
  event_id: `event-${sequence}`,
  sequence,
  timestamp: `time-${sequence}`,
  event,
  data,
  ...rest
});

test('pairs complete I/O by run, episode, operation and preserves artifact references', () => {
  const input = {
    artifact_ref: 'artifacts/request.json',
    encoding: 'json'
  };
  const output = {
    artifact_ref: 'artifacts/receipt.json',
    encoding: 'json'
  };
  const start = row(1, 'call.started', {
    operation: 'python.execute',
    input_ref: input
  }, {
    operation_id: 'same'
  });
  const done = row(4, 'call.completed', {
    operation: 'python.execute',
    output_ref: output,
    duration_ms: 12
  }, {
    operation_id: 'same'
  });
  const otherEpisode = row(2, 'call.started', {
    operation: 'python.execute',
    input_ref: 'other'
  }, {
    operation_id: 'same',
    episode_id: 'episode-b'
  });
  const otherRun = row(3, 'call.completed', {
    operation: 'python.execute',
    output_ref: 'other run'
  }, {
    operation_id: 'same',
    run_id: 'run-b'
  });
  const calls = project({
    events: {
      runtime: [done, otherRun, start, otherEpisode]
    }
  }).execution;
  assert.equal(calls.length, 3);
  const paired = calls.find(call => call.episode_id === 'episode-a' && call.input === input);
  assert.equal(paired.output, output);
  assert.equal(paired.status, 'Returned');
  assert.equal(paired.sequence, 4);
  assert.equal(paired.duration_ms, 12);
  assert.deepEqual(paired.sources, [start, done]);
});

test('partial calls distinguish missing I/O from explicit null and retain stable identity', () => {
  const start = row(1, 'call.started', {
    operation: 'knowledge.read',
    input_ref: null
  }, {
    operation_id: 'read'
  });
  const finish = row(2, 'call.completed', {
    operation: 'knowledge.read',
    output_ref: null
  }, {
    operation_id: 'read'
  });
  const pending = project({
    events: {
      runtime: [start]
    }
  }).context[0];
  const completed = project({
    events: {
      runtime: [start, finish]
    }
  }).context[0];
  assert.equal(pending.input, null);
  assert.equal(pending.output, undefined);
  assert.equal(pending.status, 'Running');
  assert.equal(completed.id, pending.id);
  assert.equal(completed.output, null);
  const finishOnly = project({
    events: {
      runtime: [finish]
    }
  }).context[0];
  assert.equal(finishOnly.input, undefined);
  assert.equal(finishOnly.output, null);
});

test('failure is never presented as returned output', () => {
  const start = row(1, 'call.started', {
    operation: 'execute',
    input_ref: [1]
  }, {
    category: 'benchmark',
    operation_id: 'move'
  });
  const failed = row(2, 'call.failed', {
    operation: 'execute',
    error_type: 'ConnectionError',
    output_ref: 'invalid'
  }, {
    category: 'benchmark',
    operation_id: 'move'
  });
  const call = project({
    events: {
      benchmark: [start, failed]
    }
  }).execution[0];
  assert.equal(call.status, 'Failed');
  assert.equal(call.output, undefined);
  assert.equal(call.error, 'ConnectionError');
  assert.deepEqual(call.input, [1]);
  const orphan = project({
    events: {
      runtime: [row(3, 'call.failed', {
        operation: 'python',
        error_type: 'TimeoutError',
        output_ref: 'invalid'
      })]
    }
  }).execution[0];
  assert.equal(orphan.status, 'Failed');
  assert.equal(orphan.output, undefined);
});

test('record-only risk results do not invent model input or pair neighbouring records', () => {
  const screen = row(2, 'screen', {
    time: 123,
    event: 'screen',
    screened_window: 9,
    risk: 7,
    reason: 'Recorded reason'
  });
  const screenCall = row(1, 'call.started', {
    operation: 'generate',
    input_ref: 'Unrelated prompt'
  }, {
    category: 'llm',
    role: 'screen',
    operation_id: 'llm'
  });
  const calls = project({
    events: {
      runtime: [screen],
      llm: [screenCall]
    }
  }).evaluation;
  assert.equal(calls.length, 1);
  assert.equal(calls[0].input, undefined);
  assert.deepEqual(calls[0].output, {
    screened_window: 9,
    risk: 7,
    reason: 'Recorded reason'
  });
  assert.equal(calls[0].status, 'Recorded');
  assert.equal(calls[0].event, screen);
});

test('maps actual memory, Python, orchestration and learning events to their own I/O', () => {
  const rows = [
    row(1, 'memory.selected', {
      observation: {
        step: 3
      },
      selection: ['unit-1']
    }),
    row(2, 'memory.appended', {
      interaction: {
        tool: 'move'
      },
      unit: {
        id: 'unit-2'
      }
    }),
    row(3, 'code_policy.cell', {
      code: 'move()',
      output: 'done',
      step_before: 3,
      step_after: 4
    }),
    row(4, 'tool_results', {
      record: {
        tool: 'python',
        input: {
          code: 'look()'
        },
        output: {
          stdout: 'seen'
        }
      }
    }),
    row(5, 'policy_window', {
      window: 2,
      start: 3,
      end: 4,
      actions: 1
    }),
    row(6, 'reflection', {
      cell: 'cell-1',
      drafts: 2
    }),
    row(7, 'publication', {
      cell: 'cell-1',
      report: {
        published: ['lesson.md']
      }
    })
  ];
  const result = project({
    events: {
      runtime: rows
    }
  });
  assert.deepEqual(result.context[0].input, {
    step: 3
  });
  assert.deepEqual(result.context[0].output, ['unit-1']);
  assert.deepEqual(result.context[1].output, {
    id: 'unit-2'
  });
  assert.equal(result.execution[0].input, 'move()');
  assert.equal(result.execution[0].output.output, 'done');
  assert.deepEqual(result.execution[1].input, {
    code: 'look()'
  });
  assert.deepEqual(result.execution[1].output, {
    stdout: 'seen'
  });
  assert.equal(result.orchestration[0].input, undefined);
  assert.equal(result.orchestration[0].output.actions, 1);
  assert.deepEqual(result.learning[0].output, {
    cell: 'cell-1',
    drafts: 2
  });
  assert.deepEqual(result.learning[1].output.report, {
    published: ['lesson.md']
  });
});

test('omits policy inference and repetitive image-only benchmark observations', () => {
  const policy = row(1, 'call.started', {
    operation: 'predict_actions'
  }, {
    category: 'policy',
    operation_id: 'policy'
  });
  const observation = row(2, 'call.completed', {
    operation: 'observe',
    output_ref: {
      images: ['x']
    }
  }, {
    category: 'benchmark',
    operation_id: 'observe'
  });
  const transition = row(3, 'robot.transition', {
    action: [1],
    next_observation: {
      images: ['x']
    }
  }, {
    category: 'benchmark'
  });
  assert.deepEqual(project({
    events: {
      policy: [{
        ...policy,
        policyCall: {
          sources: [policy]
        }
      }],
      benchmark: [observation, transition]
    }
  }), {
    orchestration: [],
    context: [],
    execution: [],
    evaluation: [],
    learning: []
  });
});

test('projects only explicit model functional roles without equating LLM use with orchestration', () => {
  const model = (sequence, role) => ({
    ...row(sequence, 'call.started', {}, {
      category: 'llm',
      role
    }),
    interaction: {
      title: role + ' model call',
      status: 'Returned',
      input: {
        prompt: role
      },
      output: {
        text: role
      },
      sources: []
    }
  });
  const result = project({
    dialogues: [model(1, 'screen'), model(2, 'planner'), model(3, 'context'), model(4, 'distiller'), model(5, 'executor'), model(6, 'vla')]
  });
  assert.equal(result.evaluation.length, 1);
  assert.equal(result.orchestration.length, 1);
  assert.equal(result.context.length, 1);
  assert.equal(result.learning.length, 1);
  assert.equal(result.execution.length, 0);
  assert.deepEqual(result.evaluation[0].input, {
    prompt: 'screen'
  });
});

test('deduplicates incremental raw records, sorts and bounds every role to 200 rows', () => {
  const rows = Array.from({
    length: 230
  }, (_, i) => row(i + 1, 'screen', {
    risk: i
  }));
  const result = project({
    events: {
      runtime: [...rows].reverse().concat(rows)
    }
  }).evaluation;
  assert.equal(result.length, 200);
  assert.equal(result[0].sequence, 31);
  assert.equal(result.at(-1).sequence, 230);
  assert.equal(project({}).evaluation.length, 0);
});

test('an explicit history limit can preserve every role row without changing the default window', () => {
  const events = {
    runtime: Array.from({
      length: 260
    }, (_, i) => row(i, 'memory.appended', {
      unit: i
    }))
  };
  assert.equal(project({
    events
  }).context.length, 200);
  const complete = project({
    events,
    limit: Infinity
  }).context;
  assert.equal(complete.length, 260);
  assert.equal(complete[0].sequence, 0);
  assert.equal(complete.at(-1).sequence, 259);
  assert.deepEqual(project({
    events,
    limit: 2
  }).context.map(item => item.sequence), [258, 259]);
  assert.deepEqual(project({
    events,
    limit: 0
  }).context, []);
});

test('llmitems alias is supported and failed model calls retain raw evidence', () => {
  const source = row(2, 'call.failed', {
    error_type: 'TimeoutError'
  }, {
    category: 'llm'
  });
  const event = {
    ...row(1, 'call.started', {}, {
      category: 'llm',
      role: 'judge'
    }),
    interaction: {
      title: 'Judge',
      status: 'Failed',
      input: null,
      output: 'not returned',
      error: 'TimeoutError',
      sources: [source]
    }
  };
  const call = project({
    llmitems: [event, event]
  }).evaluation[0];
  assert.equal(call.status, 'Failed');
  assert.equal(call.input, null);
  assert.equal(call.output, undefined);
  assert.equal(call.error, 'TimeoutError');
  assert.equal(call.sequence, 2);
  assert.equal(call.event, event);
});

test('incremental rewritten event IDs use the newest payload and preserve call identity', () => {
  const start = row(1, 'call.started', {
    operation: 'python',
    input_ref: 'code'
  }, {
    operation_id: 'python'
  });
  const done = row(2, 'call.completed', {
    operation: 'python',
    output_ref: 'old'
  }, {
    operation_id: 'python'
  });
  const rewritten = {
    ...done,
    data: {
      ...done.data,
      output_ref: 'new'
    }
  };
  const before = project({
    events: {
      runtime: [start, done]
    }
  }).execution[0];
  const after = project({
    events: {
      runtime: [start, done, rewritten]
    }
  }).execution[0];
  assert.equal(after.id, before.id);
  assert.equal(after.output, 'new');
  assert.equal(after.sources.length, 2);
  assert.equal(after.sources[1], rewritten);
});

test('unknown runtime calls are not equated with robot execution', () => {
  const unknown = row(1, 'call.completed', {
    operation: 'thirdparty.ping',
    output_ref: 'ok'
  }, {
    operation_id: 'unknown'
  });
  assert.equal(project({
    events: {
      runtime: [unknown]
    }
  }).execution.length, 0);
  assert.equal(project({
    events: {
      benchmark: [{
        ...unknown,
        category: 'benchmark'
      }]
    }
  }).execution.length, 1);
});

test('preserves both failure type and detailed diagnostic message', () => {
  const failed = row(1, 'call.failed', {
    operation: 'python',
    error_type: 'RuntimeError',
    error: 'Server rejected request'
  }, {
    operation_id: 'failed'
  });
  assert.deepEqual(project({
    events: {
      runtime: [failed]
    }
  }).execution[0].error, {
    error_type: 'RuntimeError',
    error: 'Server rejected request'
  });
});

test('normalizes a recorded model pending state for the running interaction indicator', () => {
  const event = {
    ...row(1, 'call.started', {}, {
      category: 'llm',
      role: 'screen'
    }),
    interaction: {
      status: 'Awaiting response',
      input: 'Saved prompt',
      sources: []
    }
  };
  const call = project({
    dialogues: [event]
  }).evaluation[0];
  assert.equal(call.status, 'Running');
  assert.equal(call.output, undefined);
});

test('shows saved RoboICL context records without inventing context builder inputs', () => {
  const window = {
    turn: 26,
    retained_chunks: 7,
    omitted_chunks: 18,
    retained_intervals: [
      [240, 250]
    ]
  };
  const budget = {
    phase: 'assembled_prefix',
    train_images: 24,
    image_limit: 50
  };
  const calibration = {
    artifact_ref: 'artifacts/calibration.json',
    encoding: 'json'
  };
  const checks = {
    passed: true,
    episodes: [{
      source_sha256: 'saved-hash'
    }]
  };
  const names = ['context_window', 'image_budget', 'head_calibration_context', 'train_reference_checks'];
  const values = [window, budget, calibration, checks];
  const rows = names.map((name, i) => row(i + 1, name, {
    source: `${name}.jsonl`,
    record: values[i]
  }, {
    operation_id: 'request_000026'
  }));
  const result = project({
    events: {
      runtime: rows.concat(rows)
    }
  });
  assert.equal(result.context.length, 4);
  for (const [i, call] of result.context.entries()) {
    assert.equal(call.input, undefined);
    assert.equal(call.output, values[i]);
    assert.equal(call.status, 'Recorded');
    assert.equal(call.sourceLabel, 'Runtime record');
    assert.equal(call.event, rows[i]);
  }
  assert.equal(result.context[0].title, 'Record model context window · Call 26');
  assert.equal(result.evaluation.length, 0);
  assert.equal(result.orchestration.length, 0);
  assert.equal(project({
    events: {
      llm: [{
        ...rows[0],
        category: 'llm'
      }]
    }
  }).context.length, 0);
  assert.equal(project({
    events: {
      runtime: [row(5, 'arbitrary_context_note', {
        record: window
      })]
    }
  }).context.length, 0);
});

test('context records preserve explicit null results and explicit input references', () => {
  const record = row(1, 'context_window', {
    record: null,
    input_ref: {
      step: 0
    }
  });
  const result = project({
    events: {
      runtime: [record]
    }
  }).context[0];
  assert.deepEqual(result.input, {
    step: 0
  });
  assert.equal(result.output, null);
});
