'use strict';
// Project recorded executions, never infer executed branches from source code.
function collectCellExecutions(runtime, benchmark, dialogues, view) {
  const rows = [...runtime].sort((a, b) => a.sequence - b.sequence),
    cells = [];
  for (const event of rows) {
    const projected = view(event).cell;
    if (!projected || typeof projected.code !== 'string') continue;
    const cell = {
      ...projected,
      id: event.episode_id + ':' + event.event_id,
      event,
      episode: event.episode_id,
      end: event.sequence,
      calls: projected.calls ?? null
    };
    if (!cell.call_id) {
      // Older HexaShell logs have no explicit cell number on receipts. Only use
      // the immediately following runtime record, never a code-string match.
      const next = rows.find(r => r.episode_id === cell.episode && r.sequence > event.sequence);
      const receipt = next && view(next).cell_receipt;
      if (receipt && (receipt.number == null || receipt.number === cell.number)) {
        cell.call_id = receipt.call_id;
        cell.receipt = next;
        cell.link = receipt.number == null ? 'Linked by adjacent execution receipt (legacy format)' : 'Linked by cell number and call ID';
      }
    }
    const start = rows.find(r => r.episode_id === cell.episode && r.event === 'call.started' &&
      r.data?.operation === 'python' && r.data?.tool_call_id === cell.call_id && r.sequence < cell.end);
    const audit = rows.find(r => r.episode_id === cell.episode && r.event === 'code_policy.primitives' && r.data?.cell === cell.number);
    if (audit) {
      cell.calls = view(audit).content?.calls ?? audit.data.calls;
      cell.before = audit.data.step_before;
      cell.after = audit.data.step_after;
    }
    const transitions = benchmark.filter(r => r.episode_id === cell.episode && r.event === 'robot.transition')
      .sort((a, b) => a.sequence - b.sequence);
    const span = start ? transitions.filter(r => r.sequence > start.sequence && r.sequence < cell.end) : [];
    if (cell.before == null && start) {
      const prior = transitions.filter(r => r.sequence < start.sequence).at(-1);
      const next = transitions.find(r => r.sequence > start.sequence);
      const firstStep = next ? view(next).observations?.[0]?.step : null;
      cell.before = prior ? view(prior).step : firstStep === 0 ? 0 : null;
      cell.after = span.length ? view(span.at(-1)).step : cell.before;
    }
    cell.controls = start ? (cell.before != null && cell.after != null && cell.after - cell.before === span.length ? span.length : null) :
      cell.before != null && cell.after != null ? cell.after - cell.before : null;
    cell.interaction = cell.call_id ? dialogues.find(d => d.episode_id === cell.episode &&
      d.interaction?.feedback?.some(f => f.result?.call_id === cell.call_id)) : null;
    cell.llm_inside = start ? dialogues.filter(d => d.episode_id === cell.episode &&
      d.sequence > start.sequence && d.sequence < cell.end).length : null;
    cell.status = cell.stopped ? 'Environment ended' : cell.error ? 'Code error' : 'Completed';
    cells.push(cell);
  }
  return cells;
}

function cellMediaWindow(mapping, before, after) {
  if (!Number.isFinite(mapping.fps) || mapping.fps <= 0 || !Array.isArray(mapping.frames) || before == null || after == null) return null;
  const first = mapping.frames.find(f => f.control_step === before);
  const last = mapping.frames.find(f => f.control_step === after);
  if (!first || !last || !Number.isInteger(first.frame) || !Number.isInteger(last.frame) || first.frame < 0 || last.frame < first.frame) return null;
  return {
    start: first.frame / mapping.fps,
    end: (last.frame + 1) / mapping.fps,
    timebase: mapping.timebase
  };
}
if (typeof module !== 'undefined') module.exports = {
  collectCellExecutions,
  cellMediaWindow
};
