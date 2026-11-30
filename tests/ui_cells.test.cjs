const test = require('node:test');
const assert = require('node:assert/strict');
const {
  collectCellExecutions: collect
} = require('../openrsi/ui/static/cell-content.js');
const row = (sequence, event, data = {}, projection = {}, episode = 'a') => ({
  sequence,
  event,
  data,
  projection,
  episode_id: episode,
  event_id: `${episode}:${sequence}`
});
const view = e => e.projection;
const {
  cellMediaWindow
} = require('../openrsi/ui/static/cell-content.js');
test('video mapping uses recorded frame indices, not step divided by fps', () => {
  const map = {
    fps: 25,
    frames: [{
      frame: 0,
      control_step: 20
    }, {
      frame: 1,
      control_step: 21
    }]
  };
  assert.deepEqual(cellMediaWindow(map, 20, 21), {
    start: 0,
    end: 0.08,
    timebase: undefined
  });
  assert.equal(cellMediaWindow(map, 0, 21), null);
  assert.equal(cellMediaWindow({
    ...map,
    fps: 0
  }, 20, 21), null);
});
const start = row(2, 'call.started', {
  operation: 'python',
  tool_call_id: 'call'
});
const receipt = row(8, 'tool_results', {}, {
  cell: {
    number: 1,
    call_id: 'call',
    code: 'move()\nunknown',
    error: 'NameError',
    images: []
  }
});
const frames = [row(3, 'robot.transition', {}, {
  step: 1,
  observations: [{
    step: 0
  }, {
    step: 1
  }]
}), row(4, 'robot.transition', {}, {
  step: 2,
  observations: [{
    step: 1
  }, {
    step: 2
  }]
})];
test('counts recorded controls within a cell and links the exact receipt', () => {
  const llm = {
    ...row(1, 'llm'),
    interaction: {
      feedback: [{
        result: {
          call_id: 'call'
        }
      }]
    }
  };
  const [c] = collect([start, receipt], frames, [llm], view);
  assert.equal(c.controls, 2);
  assert.equal(c.before, 0);
  assert.equal(c.after, 2);
  assert.equal(c.status, 'Code error');
  assert.equal(c.interaction, llm);
  assert.equal(c.llm_inside, 0);
});
test('does not fabricate zero motion from a missing start in a partial window', () => {
  const [c] = collect([receipt], frames, [], view);
  assert.equal(c.controls, null);
  assert.equal(c.before, undefined);
});
test('does not report a complete control count when old benchmark frames left the window', () => {
  const truncated = [row(7, 'robot.transition', {}, {
    step: 10,
    observations: [{
      step: 9
    }, {
      step: 10
    }]
  })];
  const [c] = collect([start, receipt], truncated, [], view);
  assert.equal(c.controls, null);
  assert.equal(c.before, null);
});
test('isolation by episode even when call IDs and cell numbers repeat', () => {
  const other = {
    ...start,
    episode_id: 'b'
  };
  const llm = {
    ...row(1, 'llm', {}, {}, 'b'),
    interaction: {
      feedback: [{
        result: {
          call_id: 'call'
        }
      }]
    }
  };
  const [c] = collect([other, receipt], frames, [llm], view);
  assert.equal(c.controls, null);
  assert.equal(c.interaction, undefined);
});
test('old Hex receipts require adjacency, never matching equal source code', () => {
  const cell = row(6, 'code_policy.cell', {}, {
    cell: {
      number: 1,
      code: 'robot.state()',
      before: 0,
      after: 0,
      images: []
    }
  });
  const feedback = row(7, 'tool_results', {}, {
    cell_receipt: {
      call_id: 'hex'
    }
  });
  assert.equal(collect([cell, feedback], [], [], view)[0].call_id, 'hex');
  const unrelated = row(6.5, 'other');
  assert.equal(collect([cell, unrelated, feedback], [], [], view)[0].call_id, undefined);
});
