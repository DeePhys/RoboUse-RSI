// Adapt the recording APIs to the trajectory viewer. Only the selected episode is paged.
import {
  RunStore,
  benchmarkName,
  methodLabel,
  taskTitle,
  fileURL,
  imageURL,
  renderContent
} from "./records.js";
import {
  classify,
  dialogueRole
} from "./roles.js";

function verdict(result) {
  const task = result?.task || {};
  if (task.success === true) return {
    tone: "ok",
    label: "Success"
  };
  if (task.success === false) return {
    tone: "bad",
    label: "Failed"
  };
  return {
    tone: "unknown",
    label: "Unscored"
  };
}

function timestamp(value) {
  return typeof value === "number" ? (value < 1e12 ? value * 1000 : value) : Date.parse(value);
}

function cameraFrame(observation, key, sequence) {
  const cameras = observation.images.map(img => ({
    label: img.label || img.reference?.feature || "Camera",
    src: imageURL(img, key)
  }));
  const order = label => /left/i.test(label) ? 0 : /head|overview|front/i.test(label) ? 1 : /right/i.test(label) ? 2 : 3;
  cameras.sort((a, b) => order(a.label) - order(b.label));
  return {
    step: observation.step,
    sequence,
    cameras,
    files: cameras.map(c => c.src)
  };
}

function recordedEvents(store) {
  const calls = new Map(store.dialogues.filter(row => row.operation_id).map(row => [row.operation_id, row.interaction]));
  const events = [],
    frames = [];
  let lastStep = null;
  for (const raw of store.events) {
    const view = store.view(raw),
      data = raw.data;
    const op = data.operation || raw.event;
    const done = raw.event === "call.completed" || raw.event === "call.failed";
    const call = raw.category === "llm" && done ? calls.get(raw.operation_id) : null;
    const role = classify(raw) || dialogueRole(raw) ||
      (["policy", "benchmark"].includes(raw.category) ? "execution" : raw.category === "llm" ? "orchestration" : "runtime");
    const observations = view.observations || (view.observation ? [view] : []);
    for (const obs of observations) {
      if (obs.images?.length) frames.push(cameraFrame(obs, store.key, raw.sequence));
    }
    lastStep = view.step ?? observations.at(-1)?.step ?? lastStep;
    const time = timestamp(raw.timestamp);
    const input = call?.input ?? data.input_ref ?? data.action;
    const output = call?.output ?? data.output_ref ?? data.next_observation ?? view.content;
    const usage = call?.native || op === "next" ? null : call?.usage ?? (done && raw.category === "llm" ? data.usage : null);
    events.push({
      id: raw.event_id,
      index: events.length,
      sequence: raw.sequence,
      step: lastStep,
      time: Number.isFinite(time) ? new Date(time).toLocaleTimeString("en-GB") : "—",
      timestamp: time,
      role,
      lane: raw.category,
      op,
      stage: view.status,
      title: view.title,
      status: view.status,
      counted: done && !["close", "reset", "initialize"].includes(op),
      model: call?.model || view.model,
      duration: data.duration_ms == null ? null : data.duration_ms / 1000,
      tokens: usage && Number.isFinite(usage.input_tokens) ? {
        input: usage.input_tokens,
        cached: usage.cached_input_tokens,
        output: usage.output_tokens,
        reasoning: usage.reasoning_tokens
      } : null,
      input: input == null ? null : {
        to: raw.role,
        summary: view.summary || op
      },
      output: output == null && !view.summary ? null : {
        from: raw.role,
        summary: view.summary || view.status
      },
      details: {
        record: raw.data,
        ...(call ? {
          conversation: call
        } : {})
      }
    });
  }
  return {
    events,
    frames
  };
}

export function connectViewer(ui) {
  const store = new RunStore();
  let selected = null,
    signature, media, choices = [];
  const query = new URLSearchParams(location.search);

  function select(choice) {
    if (!choice || choice.id === selected?.id) return;
    selected = choice;
    signature = null;
    media = null;
    ui.wait(choice);
    const url = new URL(location.href);
    url.searchParams.set("run", choice.key);
    if (choice.episode) url.searchParams.set("episode", choice.episode);
    else url.searchParams.delete("episode");
    history.replaceState(null, "", url);
    void store.select(choice.key, choice.episode);
  }
  store.addEventListener("runs", () => {
    choices = store.runs.flatMap(({
      key,
      manifest,
      result
    }) => {
      const ids = manifest.episodes?.length ? manifest.episodes : [""];
      return ids.map(episode => ({
        id: JSON.stringify([key, episode]),
        key,
        episode,
        title: manifest.name,
        shortName: taskTitle(manifest),
        benchmark: benchmarkName(manifest) || "—",
        method: methodLabel(manifest),
        _shortName: taskTitle(manifest),
        _taskName: taskTitle(manifest),
        _zhTask: manifest.name,
        task: manifest.name,
        outcome: ids.length === 1 ? verdict(result) : verdict(null),
        _displaySteps: "—",
        subtitle: [manifest.run_label, episode].filter(Boolean).join(" · ")
      }));
    });
    const saved = choices.find(r => r.id === selected?.id);
    if (saved && selected) Object.assign(saved, {
      outcome: selected.outcome,
      _displaySteps: selected._displaySteps,
      _thumb: selected._thumb
    });
    ui.list(choices);
    if (saved) return;
    const wanted = choices.find(r => r.key === query.get("run") && (!query.has("episode") || query.get("episode") === r.episode));
    if (!choices.length) {
      selected = null;
      if (store.key !== null) store.clearSelection();
      ui.wait(null);
      ui.message(store.listErrors.map(e => e.error).join(" · ") || "No experiment records in this directory.");
    } else select(wanted || choices[0]);
  });
  store.addEventListener("change", () => {
    if (store.error) {
      ui.message(store.error);
      return;
    }
    if (!selected || store.key !== selected.key || store.episode !== selected.episode || !store.cursor) return;
    const report = store.result,
      outcome = verdict(report);
    const revision = JSON.stringify([store.cursor, store._llmCursor, report, store.more, store.errors.length]);
    const warnings = [...store.listErrors, ...store.errors].map(e => e.error).filter(Boolean);
    if (revision === signature && media === store.media) return;
    signature = revision;
    media = store.media;
    const {
      events,
      frames
    } = recordedEvents(store);
    const maxStep = events.reduce((max, e) => Math.max(max, e.step ?? 0), 0);
    selected._displaySteps = report.task?.details?.steps ?? maxStep;
    selected.outcome = outcome;
    const cameras = frames[0]?.cameras || [];
    selected._thumb = (cameras.find(c => /head|front|overview/i.test(c.label)) || cameras[0])?.src;
    Object.assign(choices.find(r => r.id === selected.id) || {}, selected);
    if (events.length) {
      const videos = store.media.filter(m => m.episode === selected.episode || (!m.episode && store.manifest.episodes?.length === 1));
      const roles = Object.fromEntries(events.map(e => [e.role, {
        state: "active",
        note: e.title
      }]));
      ui.display({
        ...selected,
        recorded: true,
        maxStep: selected._displaySteps,
        reportedSteps: selected._displaySteps,
        zhTask: selected.subtitle,
        frames,
        events,
        roles,
        video: videos[0] ? fileURL(selected.key, videos[0].path) : null,
        videoNote: videos[0]?.path,
        status: report.execution?.status || "—",
        sessions: store.sessions
      });
    } else ui.wait(selected);
    ui.message([...new Set(warnings)].join(" · ") || (store.more ? "Loading earlier events…" : !events.length ? "Waiting for the first event in this episode." : ""));
  });
  store.start();
  window.addEventListener("pagehide", () => store.stop(), {
    once: true
  });
  return {
    select,
    details(event) {
      return renderContent(event.details, store.key);
    }
  };
}
