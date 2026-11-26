import test from 'node:test';
import assert from 'node:assert/strict';
import {
  readFile
} from 'node:fs/promises';

const source = await readFile(new URL('../openrsi/ui/static/ui-shared/data.js', import.meta.url), 'utf8');
const {
  RunStore,
  buildActivity,
  methodOf,
  outcomeLabel,
  renderContent
} = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));
const originalFetch = globalThis.fetch;
const response = value => ({
  ok: true,
  json: async () => value
});
const snapshot = (key, events = [], presentations = {}, extra = {}) => ({
  manifest: {
    name: key,
    episodes: ['episode_000'],
    experiment: {
      method: 'direct'
    }
  },
  result: {
    execution: {
      status: 'completed'
    },
    task: {
      success: false
    }
  },
  episodes: [],
  cursor: key + '-cursor',
  counts: {},
  events,
  presentations,
  resets: [],
  ...extra,
});
const event = (id, episode = 'episode_000', category = 'benchmark') => ({
  event_id: id,
  episode_id: episode,
  category,
  sequence: Number(id.replace(/\D/g, '')),
  event: 'robot.transition',
  data: {},
  timestamp: '2026-11-19T00:00:00Z',
});

test('generic labels and execution completion never imply a method or successful task', () => {
  assert.deepEqual(methodOf({
    name: 'pyrua-looks-like-name',
    experiment: {
      method: 'direct'
    }
  }), {
    id: 'direct',
    label: 'Direct'
  });
  assert.equal(methodOf({
    experiment: {
      method: 'embodied-evo'
    }
  }).id, 'embodied_evo');
  assert.equal(outcomeLabel(undefined), 'Not evaluated');
  assert.equal(outcomeLabel(false), 'Unsuccessful');
  assert.equal(outcomeLabel(true, true), 'At least one succeeded');
});

test('late responses cannot replace a newly selected run', async () => {
  let release;
  const delayed = new Promise(resolve => {
    release = resolve;
  });
  globalThis.fetch = async input => {
    const url = new URL(input, 'http://localhost');
    const key = url.searchParams.get('run');
    if (url.pathname === '/api/media') return response({
      files: []
    });
    if (url.pathname === '/api/llm') return response({
      items: [],
      cursor: key
    });
    if (key === 'old') await delayed;
    return response(snapshot(key));
  };
  try {
    const store = new RunStore();
    store.setPaused(true);
    const old = store.select('old');
    await store.select('new');
    release();
    await old;
    assert.equal(store.key, 'new');
    assert.equal(store.manifest.name, 'new');
    assert.equal(store.cursor, 'new-cursor');
    assert.equal(store.paused, true);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('stream resets discard stale observations and duplicate polls do not repeat activity', async () => {
  const before = event('evt_1'),
    after = event('evt_2');
  let phase = 0;
  globalThis.fetch = async input => {
    const url = new URL(input, 'http://localhost');
    if (url.pathname === '/api/llm') return response({
      items: [],
      cursor: 'llm'
    });
    if (url.pathname === '/api/media') return response({
      files: []
    });
    const row = phase === 0 ? before : after;
    return response(snapshot('run', [row], {
      [row.event_id]: {
        title: 'Robot control step',
        observations: [{
          step: phase,
          images: [{
            reference: {
              artifact_ref: 'artifacts/camera.png'
            }
          }]
        }],
      }
    }, {
      resets: phase === 1 ? [{
        category: 'benchmark',
        episode_id: 'episode_000'
      }] : []
    }));
  };
  try {
    const store = new RunStore();
    await store.select('run');
    assert.equal(store.frames[0].step, 0);
    phase = 1;
    await store.poll();
    assert.equal(store.frames.length, 1);
    assert.equal(store.frames[0].step, 1);
    phase = 2;
    await store.poll();
    assert.equal(store.events.length, 1);
    assert.equal(store.activity.length, 1);
    store.setPaused(true);
    const cursor = store.cursor;
    await store.poll();
    assert.equal(store.cursor, cursor);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('call grouping stays scoped to the trajectory and keeps original model call numbers', () => {
  const a = {
    ...event('evt_1', 'a', 'policy'),
    event: 'call.started',
    operation_id: 'same'
  };
  const b = {
    ...event('evt_2', 'a', 'policy'),
    event: 'call.completed',
    operation_id: 'same'
  };
  const c = {
    ...event('evt_3', 'b', 'policy'),
    event: 'call.started',
    operation_id: 'same'
  };
  const store = new RunStore();
  store.events = [a, b, c];
  store.dialogues = [{
    ...event('evt_4', 'a', 'llm'),
    interaction: {
      title: 'Model decision',
      turn: 48,
      status: 'Returned'
    }
  }];
  const rows = buildActivity(store);
  assert.equal(rows.length, 3);
  assert.equal(rows.find(row => row.type === 'policy' && row.episode === 'a').sources.length, 2);
  assert.equal(rows.find(row => row.type === 'policy' && row.episode === 'b').sources.length, 1);
  assert.match(rows.find(row => row.type === 'model').title, /^Call 48/);
});

test('large structured records stop rendering at the content budget', () => {
  const previousDocument = globalThis.document;
  globalThis.document = {
    createElement(tag) {
      return {
        tag,
        children: [],
        append(...children) {
          this.children.push(...children);
        }
      };
    }
  };
  try {
    const root = renderContent(Object.fromEntries(Array.from({
      length: 2000
    }, (_, i) => ['field' + i, 'value'])), 'run');
    let count = 0,
      notices = 0;

    function visit(node) {
      count++;
      if (node.textContent?.includes('Additional structured content')) notices++;
      node.children.forEach(visit);
    }
    visit(root);
    assert.ok(count < 1000, `created ${count} nodes`);
    assert.equal(notices, 1);
  } finally {
    globalThis.document = previousDocument;
  }
});

test('retained event and observation windows explicitly report discarded history', async () => {
  const events = Array.from({
    length: 605
  }, (_, i) => event('evt_' + (i + 1)));
  const views = Object.fromEntries(events.map((row, i) => [row.event_id, {
    title: 'Robot step',
    observations: [{
      step: i,
      images: [{
        reference: {
          artifact_ref: 'artifacts/image.png'
        }
      }]
    }]
  }]));
  globalThis.fetch = async input => {
    const url = new URL(input, 'http://localhost');
    if (url.pathname === '/api/llm') return response({
      items: [],
      cursor: 'llm',
      truncated: false
    });
    if (url.pathname === '/api/media') return response({
      files: []
    });
    return response(snapshot('run', events, views));
  };
  try {
    const store = new RunStore();
    await store.select('run');
    assert.equal(store.events.length, 600);
    assert.equal(store.frames.length, 500);
    assert.equal(store.eventTruncated, true);
    assert.equal(store.framesTruncated, true);
    assert.equal(store.truncated, false);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('model input captions distinguish repeated demonstration and current observations', () => {
  const previousDocument = globalThis.document;
  globalThis.document = {
    createElement(tag) {
      return {
        tag,
        children: [],
        append(...children) {
          this.children.push(...children);
        },
        addEventListener() {}
      };
    }
  };
  try {
    const ref = {
      artifact_ref: 'artifacts/same.png',
      sha256: 'same'
    };
    const root = renderContent({
      images: [{
        ...ref
      }, {
        ...ref
      }]
    }, 'run', {
      imageContext: [{
        reference: ref,
        source: 'TRAIN',
        step: 0,
        current: false
      }, {
        reference: ref,
        source: 'LIVE',
        step: 417,
        current: true
      }, ]
    });
    const captions = [];

    function visit(node) {
      if (node.tag === 'figcaption') captions.push(node.textContent);
      node.children.forEach(visit);
    }
    visit(root);
    assert.deepEqual(captions, ['Expert demonstration · step 0', 'Current observation · step 417']);
  } finally {
    globalThis.document = previousDocument;
  }
});
