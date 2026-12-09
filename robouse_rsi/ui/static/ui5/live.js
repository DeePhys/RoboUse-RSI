import {
  RunStore,
  benchmarkName,
  methodLabel,
  taskTitle,
  fileURL,
  thumbnailURL,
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
  const order = label => {
    if (/left/i.test(label)) return 0;
    if (/head|overview|front/i.test(label)) return 1;
    if (/right/i.test(label)) return 2;
    return 3;
  };
  cameras.sort((a, b) => order(a.label) - order(b.label));
  return {
    step: observation.step,
    sequence,
    cameras,
    files: cameras.map(c => c.src)
  };
}

function clipText(value, limit = 300) {
  if (typeof value !== "string") return "";
  const cleaned = value.trim().replace(/\n{3,}/g, "\n\n");
  return cleaned.length <= limit ? cleaned : cleaned.slice(0, limit - 1).trimEnd() + "…";
}

function messageText(content) {
  if (typeof content === "string") return content.trim();
  if (Array.isArray(content)) {
    const parts = [];
    for (const item of content) {
      if (typeof item === "string" && item.trim()) parts.push(item.trim());
      else if (item && typeof item === "object" && ["text", "input_text", "output_text"].includes(item.type) && typeof item.text === "string" && item.text.trim()) {
        parts.push(item.text.trim());
      }
    }
    return parts.join("\n").trim();
  }
  if (content && typeof content === "object" && typeof content.text === "string") return content.text.trim();
  return "";
}

function promptExcerpts(input) {
  if (!input || typeof input !== "object") return [];
  let systemText = "";
  const userTexts = [];
  if (Array.isArray(input.messages)) {
    for (const msg of input.messages) {
      if (!msg || typeof msg !== "object") continue;
      const role = String(msg.role || "").toLowerCase();
      const text = messageText(msg.content);
      if (!text) continue;
      if ((role === "system" || role === "developer") && !systemText) systemText = text;
      else if (role === "user") userTexts.push(text);
    }
  }
  if (!systemText) {
    for (const key of ["system", "system_prompt", "instructions"]) {
      const val = messageText(input[key]);
      if (val) {
        systemText = val;
        break;
      }
    }
  }
  let userText = "";
  if (userTexts.length) {
    const latest = userTexts.at(-1);
    const substantive = latest.split("\n").some(line => line.trim() && !/^\s*\[picture\b/i.test(line));
    userText = substantive ? latest : userTexts[0];
  } else {
    for (const key of ["user_prompt", "prompt", "instruction", "text_prompt"]) {
      const val = messageText(input[key]);
      if (val) {
        userText = val;
        break;
      }
    }
  }
  const prompts = [];
  if (systemText) prompts.push({
    label: "System Prompt",
    text: clipText(systemText, 300)
  });
  if (userText) prompts.push({
    label: "User Prompt",
    text: clipText(userText, 320)
  });
  return prompts;
}

function outputPreview(output) {
  if (typeof output === "string") return clipText(output, 220);
  if (!output || typeof output !== "object") return "";
  const message = output.choices?.[0]?.message;
  if (message && typeof message === "object") {
    const parts = [];
    const text = messageText(message.content);
    if (text) parts.push(clipText(text, 180));
    if (Array.isArray(message.tool_calls) && message.tool_calls.length) {
      const calls = message.tool_calls.slice(0, 3).map(tc => {
        const fn = tc?.function;
        if (!fn?.name) return "";
        const args = typeof fn.arguments === "string" ? fn.arguments.trim() : "";
        return args ? `${fn.name}(${clipText(args, 100)})` : fn.name;
      }).filter(Boolean);
      if (calls.length) parts.push("Tool call: " + calls.join("; "));
    }
    if (parts.length) return clipText(parts.join(" · "), 260);
  }
  for (const key of ["answer", "text", "output_text", "message", "summary"]) {
    if (typeof output[key] === "string" && output[key].trim()) return clipText(output[key], 220);
  }
  return "";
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
    const prompts = view.prompts?.length ? view.prompts : promptExcerpts(input);
    const inputSummary = view.input_summary || (prompts.length ? "" : (view.summary || op));
    const outSummary = view.output_summary || outputPreview(output) || (output != null || (!prompts.length && input == null) ? (view.summary || view.status) : "");
    const hasOutput = output != null || Boolean(view.output_summary) || (Boolean(view.summary) && !prompts.length && input == null);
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
      source: view.source || null,
      input: input == null && !prompts.length ? null : {
        to: raw.role,
        summary: inputSummary,
        ...(prompts.length ? {
          prompts
        } : {})
      },
      output: !hasOutput ? null : {
        from: raw.role,
        summary: outSummary || view.status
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

function episodeChoices({
  key,
  manifest,
  result,
  episodes
}) {
  const ids = manifest.episodes?.length ? manifest.episodes : [""];
  const shortName = taskTitle(manifest);
  return ids.map(episode => {
    const epResult = (episodes && episode && episodes[episode]) || (ids.length === 1 ? result : null);
    const steps = epResult?.task?.details?.steps;
    return {
      id: JSON.stringify([key, episode]),
      key,
      episode,
      title: manifest.name,
      shortName,
      benchmark: benchmarkName(manifest) || "—",
      method: methodLabel(manifest),
      _shortName: shortName,
      _taskName: shortName,
      _zhTask: manifest.name,
      task: manifest.name,
      outcome: verdict(epResult),
      _displaySteps: Number.isInteger(steps) ? steps : "—",
      _thumb: thumbnailURL(key, episode),
      subtitle: [manifest.run_label, episode].filter(Boolean).join(" · ")
    };
  });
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
    choices = store.runs.flatMap(episodeChoices);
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
    const frameThumb = (cameras.find(c => /head|front|overview/i.test(c.label)) || cameras[0])?.src;
    if (frameThumb) selected._thumb = frameThumb;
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
