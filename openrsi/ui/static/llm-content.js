'use strict';
// Reading view for model messages. Protocol structure remains in developer details.
function renderLLMContent(value, run, label = 'Message', options = {}) {
  const root = node('div', 'llm-content');
  const imageContexts = new Map(),
    boundImages = new WeakMap(),
    annotateImages = Array.isArray(options.imageContext);
  const imageIdentity = ref => typeof ref?.artifact_ref === 'string' ? JSON.stringify([ref.artifact_ref, ref.sha256 ?? null]) : null;
  for (const context of annotateImages ? options.imageContext : []) {
    const key = imageIdentity(context?.reference);
    if (key === null) continue;
    if (!imageContexts.has(key)) imageContexts.set(key, []);
    imageContexts.get(key).push(context);
  }

  function bindImage(ref) {
    const context = imageContexts.get(imageIdentity(ref))?.shift() ?? null;
    if (boundImages.has(ref)) {
      const provenance = value => JSON.stringify([value?.source, value?.step, value?.current, value?.episode_id]);
      // Parsed JSON has distinct reference objects per occurrence. For in-memory
      // aliases with conflicting provenance, neither occurrence can be identified.
      if (provenance(boundImages.get(ref)) !== provenance(context)) boundImages.set(ref, null);
    } else boundImages.set(ref, context);
  }

  function bindImages(item) {
    if (!item || typeof item !== 'object') return;
    if (Array.isArray(item)) {
      item.forEach(bindImages);
      return;
    }
    if (Object.hasOwn(item, 'artifact_ref')) {
      if (imageRef(item)) bindImage(item);
      return;
    }
    if (item.type === 'image' && item.data?.artifact_ref) {
      bindImage(item.data);
      return;
    }
    for (const [key, child] of Object.entries(item))
      if (!['settings', 'schema', 'tools'].includes(key)) bindImages(child);
  }
  // Follow public attachment order before the reading view rearranges wrappers.
  // Lazy-loaded attachments were not part of this evidence and stay unlabelled.
  if (annotateImages) bindImages(value);

  function imageLabel(ref, title) {
    if (!annotateImages) return title;
    const context = boundImages.get(ref);
    const source = context?.source;
    if (source !== 'TRAIN' && source !== 'LIVE') return 'Source not recorded';
    const name = source === 'TRAIN' ? 'Expert demonstration' : context.current === true ? 'Current observation' : 'Episode history';
    return name + (Number.isInteger(context.step) && context.step >= 0 ? ' · step ' + context.step : '');
  }
  const roles = {
    system: 'System instructions',
    developer: 'Developer instructions',
    user: 'User',
    assistant: 'Model',
    tool: 'Tool feedback'
  };
  const labels = {
    instruction: 'Task',
    trigger: 'Trigger',
    step: 'Control step',
    status: 'Status',
    executed_steps: 'Executed steps',
    task_success: 'Task success',
    success: 'Succeeded',
    stop_reason: 'Stop reason',
    content: 'Content',
    text: 'Text',
    observation: 'Observation',
    images: 'Image',
    feedback: 'Feedback',
    data: 'Data',
    outcome: 'Outcome',
    path: 'Path',
    files: 'Files',
    camera: 'Camera',
    text_prompt: 'Target description',
    world_xyz: 'World coordinates',
    arguments: 'Arguments',
    result: 'Result',
    summary: 'Summary',
    reason: 'Reason',
    note: 'Model notes',
    intent: 'Call intent',
    policy: 'Policy',
    max_steps: 'Maximum steps'
  };
  const readable = key => labels[key] || key;

  function card(parent, title) {
    const el = node('article', 'message-card');
    el.append(node('div', 'message-label', title));
    const body = node('div', 'message-body');
    el.append(body);
    parent.append(el);
    return body;
  }

  function text(parent, value) {
    const paragraph = node('pre', 'message-text', value);
    parent.append(paragraph);
    if (value.length > 1800) {
      paragraph.classList.add('message-long');
      const expand = node('button', 'text-toggle', 'Show more');
      expand.addEventListener('click', () => {
        const collapsed = paragraph.classList.toggle('message-long');
        expand.textContent = collapsed ? 'Show more' : 'Show less';
      });
      parent.append(expand);
    }
  }

  function imageRef(ref) {
    return /\.(png|jpe?g|webp)$/i.test(ref.artifact_ref || '') || /^data:image\/(png|jpeg|webp);/.test(ref.header || '');
  }

  function attachment(parent, ref, title) {
    if (imageRef(ref)) {
      parent.append(imageTile({
        reference: ref,
        label: imageLabel(ref, title),
        encoding: 'raster'
      }, run));
      return;
    }
    if (!['json', 'text'].includes(ref.encoding) && !/\.(json|txt)$/.test(ref.artifact_ref)) {
      const link = node('a', 'message-download', `${title} · Download attachment${ref.shape?' ('+ref.shape.join(' × ')+')':''}`);
      link.href = fileURL(run, ref.artifact_ref);
      parent.append(link);
      return;
    }
    const box = node('div', 'message-attachment');
    box.append(node('span', 'muted', 'Loading content…'));
    parent.append(box);
    (async () => {
      try {
        const response = await fetch(fileURL(run, ref.artifact_ref), {
          signal: AbortSignal.timeout(15000)
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        if (Number(response.headers.get('Content-Length')) > 4 * 1024 * 1024) throw new Error('Content exceeds 4 MiB');
        const bytes = await response.arrayBuffer();
        if (bytes.byteLength > 4 * 1024 * 1024) throw new Error('Content exceeds 4 MiB');
        if (ref.sha256 && window.crypto?.subtle) {
          const digest = await crypto.subtle.digest('SHA-256', bytes);
          const hex = [...new Uint8Array(digest)].map(b => b.toString(16).padStart(2, '0')).join('');
          if (hex !== ref.sha256) throw new Error('Attachment checksum mismatch');
        }
        const content = new TextDecoder().decode(bytes);
        box.replaceChildren();
        append(box, ref.encoding === 'json' || ref.artifact_ref.endsWith('.json') ? JSON.parse(content) : content, title);
      } catch (error) {
        box.replaceChildren(node('p', 'muted', 'Could not load: ' + error.message));
        const link = node('a', '', 'Download original attachment');
        link.href = fileURL(run, ref.artifact_ref);
        box.append(link);
      }
    })();
  }

  function data(parent, value, prefix = '', hideProtocol = true) {
    // One flat field list for structured evidence: no content / index accordion chains.
    if (value?.artifact_ref) {
      attachment(parent, value, prefix || 'Attachment');
      return;
    }
    if (value && typeof value === 'object' && !Array.isArray(value)) {
      for (const [key, child] of Object.entries(value)) {
        if (hideProtocol && protocolKeys.has(key)) continue;
        const name = [prefix, readable(key)].filter(Boolean).join(' · ');
        if (child?.artifact_ref) {
          const line = node('div', 'message-field');
          line.append(node('strong', '', name));
          attachment(line, child, name);
          parent.append(line);
        } else if (child && typeof child === 'object' && !Array.isArray(child)) data(parent, child, name, hideProtocol);
        else field(parent, name, child, hideProtocol);
      }
      return;
    }
    field(parent, prefix || 'Content', value, hideProtocol);
  }

  function field(parent, name, value, hideProtocol = true) {
    const line = node('div', 'message-field');
    line.append(node('strong', '', name));
    if (Array.isArray(value) && value.some(v => v && typeof v === 'object')) {
      for (const item of value) {
        const entry = node('div', 'message-list-entry');
        data(entry, item, '', hideProtocol);
        line.append(entry);
      }
    } else if (Array.isArray(value)) text(line, value.every(v => typeof v === 'number') ? JSON.stringify(value) : value.map(v => typeof v === 'string' ? v : JSON.stringify(v)).join('\n'));
    else text(line, value === null ? 'Not provided' : String(value));
    parent.append(line);
  }

  function tool(parent, value) {
    const body = card(parent, 'Tool call · ' + (value.name || value.function?.name || 'Tool'));
    let args = value.arguments ?? value.function?.arguments ?? value.input ?? {};
    if (typeof args === 'string') {
      try {
        args = JSON.parse(args);
      } catch {
        text(body, args);
        return;
      }
    }
    if (args && typeof args === 'object' && !Object.keys(args).length) body.append(node('p', 'muted', 'No arguments supplied for this call.'));
    else data(body, args, '', false);
    for (const [key, child] of Object.entries(value))
      if (!['kind', 'type', 'name', 'arguments', 'input', 'function'].includes(key) && !protocolKeys.has(key) && child != null) data(body, child, readable(key));
  }

  function feedback(parent, value) {
    const evidence = value.evidence || value;
    const outcome = evidence.outcome;
    const body = card(parent, 'Tool feedback');
    if (Array.isArray(value.images) && value.images.length) {
      const gallery = node('div', 'image-gallery detail-gallery');
      value.images.forEach((ref, i) => append(gallery, ref, 'Observation image ' + (i + 1)));
      body.append(gallery);
    }
    if (outcome) {
      const meta = [evidence.step != null ? 'Control step ' + evidence.step : null, outcome.executed_steps != null ? 'Executed ' + outcome.executed_steps + ' steps' : null, outcome.status].filter(v => v != null).join(' · ');
      body.append(node('p', 'message-note', meta));
      data(body, outcome.data);
      for (const [key, child] of Object.entries(outcome))
        if (!['data', 'status', 'executed_steps'].includes(key)) data(body, child, readable(key));
      for (const [key, child] of Object.entries(evidence))
        if (!['outcome', 'step'].includes(key)) data(body, child, readable(key));
    } else if (value.content != null || value.result != null) append(body, value.content ?? value.result, 'Returned content');
    else data(body, evidence);
  }

  function append(parent, item, title) {
    if (item === null || item === undefined) {
      parent.append(node('p', 'muted', 'No content provided'));
      return;
    }
    if (typeof item === 'string') {
      text(parent, item);
      return;
    }
    if (item.artifact_ref) {
      attachment(parent, item, title);
      return;
    }
    if (Array.isArray(item)) {
      for (const part of item) append(parent, part, title);
      return;
    }
    if (typeof item !== 'object') {
      text(parent, String(item));
      return;
    }
    if (item.start) {
      const start = item.start;
      if (start.instructions) append(card(parent, 'System instructions'), start.instructions, 'System instructions');
      if (start.prompt) append(card(parent, 'Task input'), start.prompt, 'Task input');
      if (start.images?.length) append(card(parent, 'Initial observation'), start.images, 'Initial observation');
      if (start.tools?.length) {
        const tools = node('details', 'message-tools');
        tools.append(node('summary', '', `Available tools (${start.tools.length})`));
        for (const tool of start.tools) {
          const body = card(tools, tool.name || tool.function?.name || 'Tool');
          text(body, tool.description || tool.function?.description || '');
          if (tool.parameters || tool.function?.parameters) text(body, JSON.stringify(tool.parameters || tool.function.parameters, null, 2));
          for (const [key, child] of Object.entries(tool))
            if (!['name', 'description', 'parameters', 'function'].includes(key)) data(body, child, readable(key));
        }
        parent.append(tools);
      }
      const settings = Object.fromEntries(Object.entries(start).filter(([key]) => !['instructions', 'prompt', 'images', 'tools'].includes(key)));
      if (Object.keys(settings).length) {
        const details = node('details', 'message-tools');
        details.append(node('summary', '', 'Output constraints & session settings'));
        text(details, JSON.stringify(settings, null, 2));
        parent.append(details);
      }
      if (item.feedback?.length) item.feedback.forEach(f => feedback(parent, f));
      for (const [key, child] of Object.entries(item))
        if (!['start', 'feedback'].includes(key)) data(parent, child, readable(key));
      return;
    }
    if (Array.isArray(item.feedback)) {
      item.feedback.forEach(f => feedback(parent, f));
      for (const [key, child] of Object.entries(item))
        if (key !== 'feedback') data(parent, child, readable(key));
      return;
    }
    if (item.evidence) {
      feedback(parent, item);
      return;
    }
    if (item.kind === 'call' && Array.isArray(item.calls)) {
      for (const call of item.calls) tool(parent, call);
      if (!item.calls.length) parent.append(node('p', 'muted', 'No tool calls in this list.'));
      for (const [key, child] of Object.entries(item))
        if (!['kind', 'calls'].includes(key) && !protocolKeys.has(key) && child != null) data(parent, child, readable(key));
      return;
    }
    if (item.kind === 'call' || item.type === 'function_call' || item.type === 'tool_use' || (item.type === 'function' && item.function)) {
      tool(parent, item);
      return;
    }
    if (item.type === 'image' && item.data?.artifact_ref) {
      parent.append(imageTile({
        reference: item.data,
        label: imageLabel(item.data, title),
        encoding: item.data.encoding === 'base64' ? 'raster' : 'base64'
      }, run));
      return;
    }
    if ((item.type === 'image_url' || item.type === 'input_image') && (item.image_url?.url || item.image_url)) {
      append(parent, item.image_url.url || item.image_url, 'Image');
      return;
    }
    if (item.role || item.type === 'message') {
      const body = card(parent, roles[item.role] || item.role || 'Model');
      if (item.content != null) append(body, item.content, title);
      if (item.tool_calls) append(body, item.tool_calls, 'Tool call');
      for (const [key, child] of Object.entries(item))
        if (!['role', 'type', 'content', 'tool_calls'].includes(key) && !protocolKeys.has(key)) data(body, child, readable(key));
      return;
    }
    if (['text', 'input_text', 'output_text'].includes(item.type)) {
      append(parent, item.text, title);
      for (const [key, child] of Object.entries(item))
        if (!['type', 'text'].includes(key)) data(parent, child, readable(key));
      return;
    }
    if (Object.hasOwn(item, 'instruction') && Object.hasOwn(item, 'trigger')) {
      data(parent, item.instruction, 'Task');
      const context = node('details', 'message-tools');
      context.append(node('summary', '', 'Additional context'));
      data(context, item.trigger);
      parent.append(context);
      for (const [key, child] of Object.entries(item))
        if (!['instruction', 'trigger'].includes(key)) data(parent, child, readable(key));
      return;
    }
    const wrappers = ['messages', 'input', 'output', 'items', 'content', 'choices'];
    const wrapped = wrappers.filter(key => Object.hasOwn(item, key));
    if (wrapped.length) {
      for (const key of wrapped) {
        if (key === 'choices') {
          for (const choice of item.choices) append(parent, choice.message || choice.delta || choice, title);
        } else append(parent, item[key], title);
      }
      for (const [key, child] of Object.entries(item))
        if (!wrapped.includes(key) && !protocolKeys.has(key)) data(parent, child, readable(key));
      return;
    }
    data(parent, item);
  }
  append(root, value, label);
  return root;
}
