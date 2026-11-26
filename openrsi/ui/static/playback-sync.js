'use strict';

// Link saved observations and module stages by their recorded occurrence, not
// by slider percentages: a model call may span many seconds without a new frame.
(function(root) {
  const list = value => Array.isArray(value) ? value : [];
  const finite = value => typeof value === 'number' && Number.isFinite(value);
  const time = value => typeof value === 'string' && value ? Date.parse(value) : NaN;
  const stageAnchor = step => ({
    episode_id: step?.episode_id ?? step?.source?.episode_id,
    timestamp: step?.timestamp ?? step?.source?.timestamp,
    sequence: step?.sequence ?? step?.source?.sequence,
  });
  const sameEpisode = (a, b) => a?.episode_id != null && b?.episode_id != null &&
    a.episode_id === b.episode_id;

  function compare(a, b) {
    if (!sameEpisode(a, b)) return null;
    const left = time(a.timestamp),
      right = time(b.timestamp);
    if (Number.isFinite(left) && Number.isFinite(right)) {
      if (left !== right) return left - right;
      return finite(a.sequence) && finite(b.sequence) ? a.sequence - b.sequence : 0;
    }
    // Sequence numbers are only comparable inside this episode. Zero is valid.
    return finite(a.sequence) && finite(b.sequence) ? a.sequence - b.sequence : null;
  }

  function frameOrder(a, b) {
    const order = compare(a.event, b.event);
    if (order !== 0) return order;
    const left = a.view?.step,
      right = b.view?.step;
    if (finite(left) && finite(right) && left !== right) return left - right;
    const phases = {
      before: 0,
      observation: 1,
      after: 2
    };
    return (phases[a.phase] ?? 1) - (phases[b.phase] ?? 1);
  }

  function frameForStep(frames, step) {
    const anchor = stageAnchor(step);
    let selected = null;
    for (const frame of list(frames)) {
      const order = compare(frame?.event, anchor);
      if (order === null || order > 0) continue;
      if (!selected || frameOrder(frame, selected) > 0) selected = frame;
    }
    return selected;
  }

  function stepForFrame(timeline, frame) {
    const anchor = frame?.event;
    if (!anchor || anchor.episode_id == null) return null;
    const before = frame.phase === 'before';
    const candidates = list(timeline).filter(step => sameEpisode(stageAnchor(step), anchor));
    // The before image belongs to the state before this transition. Its shared
    // event ID must not move the flow to the transition's after state.
    if (!before && anchor.event_id != null) {
      const exact = candidates.find(step => step?.source?.event_id === anchor.event_id);
      if (exact) return exact;
    }
    let selected = null;
    for (const step of candidates) {
      const point = stageAnchor(step),
        order = compare(point, anchor);
      if (order === null || order > 0 || (before && (order === 0 ||
          (finite(point.sequence) && finite(anchor.sequence) && point.sequence >= anchor.sequence)))) continue;
      if (!selected || compare(point, stageAnchor(selected)) > 0) selected = step;
    }
    return selected;
  }

  function playbackEntries(timeline, stages, frames, {
    start = 0,
    end = timeline.length - 1,
    episode_id
  } = {}) {
    const inEpisode = step => episode_id == null || stageAnchor(step).episode_id === episode_id;
    const indices = new Map(timeline.map((step, index) => [step, index]));
    const sourceKey = event => JSON.stringify([event?.episode_id, event?.event_id]);
    const sources = new Map(timeline.filter(step => step.source?.event_id != null)
      .map(step => [sourceKey(step.source), indices.get(step)]));
    const positions = new Map();
    for (const stage of stages) {
      if (stage.end < start || stage.start > end) continue;
      const index = Math.min(stage.end, end);
      if (timeline[index] && inEpisode(timeline[index])) positions.set(index, {
        index,
        step: timeline[index]
      });
    }
    const observations = [];
    for (const frame of frames) {
      const index = (frame.phase !== 'before' ? sources.get(sourceKey(frame.event)) : undefined) ??
        indices.get(stepForFrame(timeline, frame));
      if (index == null || index < start || index > end || !inEpisode(timeline[index])) continue;
      // A folded execute/observe stage may span many saved camera frames.
      // Replay each of them while keeping the flow at its actual source step.
      observations.push({
        index,
        step: timeline[index],
        frame
      });
      positions.delete(index);
    }
    return [...positions.values(), ...observations].sort((a, b) => a.index - b.index ||
      (a.frame && b.frame ? frameOrder(a.frame, b.frame) : 0));
  }

  const api = {
    frameForStep,
    stepForFrame,
    playbackEntries
  };
  root.RoboUsePlayback = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(globalThis);
