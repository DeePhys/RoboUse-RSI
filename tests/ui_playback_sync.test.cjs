const test = require('node:test');
const assert = require('node:assert/strict');
const {
  frameForStep,
  stepForFrame,
  playbackEntries
} = require('../openrsi/ui/static/playback-sync.js');

const event = (sequence, second, episode_id = 'episode_000') => ({
  episode_id,
  sequence,
  event_id: `evt_${sequence}`,
  timestamp: `2026-11-11T11:59:${String(second).padStart(2, '0')}Z`,
});
const frame = (step, source, phase = 'observation') => ({
  identity: `${source.episode_id}:${step}`,
  event: source,
  view: {
    step,
    images: []
  },
  phase,
});
const stage = (source, phase = 'record') => ({
  id: `stage_${source.event_id}`,
  ...source,
  source,
  phase
});

test('Spotter decisions keep the preceding frame and transition completion reveals the next one', () => {
  const first = frame(0, event(5, 22));
  const transition = event(12, 24);
  const before = frame(0, transition, 'before');
  const after = frame(1, transition, 'after');
  const frames = [after, first, before]; // Input ordering is not an assumption.
  const infer = stage(event(9, 23), 'start');
  const execute = stage(event(11, 24), 'start');
  const transitioned = stage(transition);
  const completed = stage(event(13, 24), 'end');
  assert.equal(frameForStep(frames, infer), first);
  assert.equal(frameForStep(frames, execute), first);
  assert.equal(frameForStep(frames, transitioned), after);
  assert.equal(frameForStep(frames, completed), after);
  assert.equal(stepForFrame([infer, execute, transitioned, completed], after), transitioned);
});

test('a before-only observation selects the stage preceding its shared transition event', () => {
  const transition = event(12, 24);
  const before = frame(0, transition, 'before');
  const execute = stage(event(11, 24), 'start');
  const transitioned = stage(transition);
  assert.equal(stepForFrame([transitioned, execute], before), execute);
  assert.equal(stepForFrame([transitioned], before), null);
  assert.equal(frameForStep([before], stage(event(11, 24))), null);
  assert.equal(frameForStep([before], transitioned), before);
});

test('a model stage between observations uses the last observed state without looking ahead', () => {
  const previous = frame(10, event(39, 29), 'after');
  const next = frame(11, event(58, 44), 'after');
  const model = stage(event(45, 30), 'start');
  assert.equal(frameForStep([next, previous], model), previous);
  assert.equal(frameForStep([next], model), null);
  assert.equal(stepForFrame([model], previous), null);
});

test('RoboICL scene evidence selects its execution record, independently of subsequent context ingestion', () => {
  const observed = {
    ...event(36, 31),
    event: 'observation.received',
    data: {
      source: 'observations.jsonl'
    }
  };
  const capture = {
    ...stage(observed),
    moduleId: 'execution'
  };
  const context = {
    ...stage(event(37, 31), 'end'),
    moduleId: 'context'
  };
  const picture = frame(1, observed);
  assert.equal(stepForFrame([context, capture], picture), capture);
  assert.equal(stepForFrame([context, capture], picture).moduleId, 'execution');
  assert.equal(frameForStep([picture], context), picture);
});

test('repeated timestamps use sequence and never join episodes whose steps restart at zero', () => {
  const first = frame(0, event(0, 22));
  const later = frame(1, event(2, 22));
  const other = frame(0, event(0, 22, 'episode_001'));
  const same = stage(event(1, 22));
  const reset = stage(event(0, 22, 'episode_001'));
  assert.equal(frameForStep([other, later, first], same), first);
  assert.equal(frameForStep([first, later, other], reset), other);
  assert.equal(frameForStep([first, later], reset), null);
  assert.equal(stepForFrame([same, reset], other), reset);
  assert.equal(stepForFrame([same], other), null);
});

test('invalid timestamps fall back to same-episode sequence, including sequence and event ID zero', () => {
  const source = {
    episode_id: 0,
    sequence: 0,
    event_id: 0,
    timestamp: 'not-a-date'
  };
  const picture = frame(0, source);
  const first = stage(source);
  const next = stage({
    ...source,
    sequence: 1,
    event_id: 1,
    timestamp: null
  });
  const future = frame(2, {
    ...source,
    sequence: 2,
    event_id: 2,
    timestamp: undefined
  });
  assert.equal(frameForStep([future, picture], next), picture);
  assert.equal(stepForFrame([next, first], picture), first);
  assert.equal(stepForFrame([first], {
    ...picture,
    phase: 'before'
  }), null);
  assert.equal(frameForStep([picture], {
    source: next.source
  }), picture);
});

test('native step and after phase break same-event frame ties', () => {
  const source = event(10, 30);
  const before = frame(10, source, 'before');
  const after = frame(11, source, 'after');
  const sameStepAfter = frame(10, source, 'after');
  assert.equal(frameForStep([after, before], stage(source)), after);
  assert.equal(frameForStep([sameStepAfter, before], stage(source)), sameStepAfter);
});

test('unmatched source IDs fall back to the preceding stage, with no missing-data fabrication', () => {
  const point = stage(event(5, 22));
  const picture = frame(1, event(7, 24));
  assert.equal(stepForFrame([stage(event(9, 25)), point], picture), point);
  for (const frames of [null, undefined, [],
      [null],
      [{}]
    ]) assert.equal(frameForStep(frames, point), null);
  for (const timeline of [null, undefined, [],
      [null],
      [{}]
    ]) assert.equal(stepForFrame(timeline, picture), null);
  assert.equal(frameForStep([picture], null), null);
  assert.equal(stepForFrame([point], null), null);
  assert.equal(frameForStep([frame(0, {
    episode_id: 'episode_000'
  })], point), null);
  assert.equal(stepForFrame([{
    episode_id: 'episode_000'
  }], picture), null);
});

test('stage playback includes every saved observation inside a folded execution chunk', () => {
  const timeline = Array.from({
    length: 8
  }, (_, index) => stage(event(index, 20 + index)));
  const frames = [frame(0, timeline[1].source), frame(1, timeline[3].source),
    frame(2, timeline[4].source), frame(3, timeline[5].source)
  ];
  const stages = [{
    start: 0,
    end: 1
  }, {
    start: 2,
    end: 6
  }, {
    start: 7,
    end: 7
  }];
  const entries = playbackEntries(timeline, stages, [...frames].reverse());
  assert.deepEqual(entries.filter(item => item.frame).map(item => item.frame.view.step), [0, 1, 2, 3]);
  assert.deepEqual(entries.map(item => item.index), [1, 3, 4, 5, 6, 7]);
  // Crossing stage groups are clipped to the selected cycle, not replayed
  // across its boundary; observation 0 and the later outcome stay outside it.
  const cycle = playbackEntries(timeline, stages, frames, {
    start: 2,
    end: 5
  });
  assert.deepEqual(cycle.map(item => item.index), [3, 4, 5]);
});

test('playback preserves multiple frames mapped to one stage and transition-before state', () => {
  const first = stage(event(1, 21)),
    transition = stage(event(4, 24));
  const timeline = [first, transition];
  const frames = [frame(0, transition.source, 'before'), frame(1, transition.source, 'after')];
  const entries = playbackEntries(timeline, [{
    start: 0,
    end: 1
  }], frames);
  assert.deepEqual(entries.map(item => [item.index, item.frame.view.step]), [
    [0, 0],
    [1, 1]
  ]);
  const unprojected = [frame(2, event(5, 25)), frame(3, event(6, 26))];
  assert.deepEqual(playbackEntries(timeline, [{
      start: 0,
      end: 1
    }], unprojected)
    .map(item => item.frame.view.step), [2, 3]);
});

test('continuous playback stays in the selected trajectory even when other episodes interleave', () => {
  const timeline = [stage(event(1, 20)), stage(event(1, 21, 'episode_001')),
    stage(event(2, 22)), stage(event(2, 23, 'episode_001')), stage(event(3, 24))
  ];
  const stages = timeline.map((step, index) => ({
    step,
    start: index,
    end: index
  }));
  const frames = timeline.map((step, index) => frame(index, step.source));
  const entries = playbackEntries(timeline, stages, frames, {
    episode_id: 'episode_000'
  });
  assert.deepEqual(entries.map(entry => entry.index), [0, 2, 4]);
  assert.ok(entries.every(entry => entry.frame.event.episode_id === 'episode_000'));
  assert.deepEqual(playbackEntries(timeline, stages, frames, {
      episode_id: 'episode_001'
    })
    .map(entry => entry.index), [1, 3]);
});
