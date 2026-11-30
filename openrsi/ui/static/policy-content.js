'use strict';
// Pair only the same run/episode/operation; preserve evidence and a stable card identity.
function groupPolicyCalls(events, present) {
  const groups = new Map(),
    other = [];
  const rows = events.flatMap(event => event.policyCall?.sources || [event]);
  const unique = [...new Map(rows.map(event => [event.event_id, event])).values()].sort((a, b) => a.sequence - b.sequence);
  for (const event of unique) {
    if (event.category !== 'policy' || !event.operation_id || !['call.started', 'call.completed', 'call.failed'].includes(event.event)) {
      other.push(event);
      continue;
    }
    const key = JSON.stringify([event.run_id, event.episode_id, event.operation_id]);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(event);
  }
  for (const sources of groups.values()) {
    const first = sources[0],
      last = sources[sources.length - 1];
    const data = Object.assign({}, ...sources.map(event => event.data));
    const views = sources.map(present),
      finalView = views[views.length - 1];
    const images = [...new Map(views.flatMap(view => view.images || []).map(image => [JSON.stringify(image.reference), image])).values()];
    const summary = [...new Set(views.map(view => view.summary).filter(Boolean))].join(' · ');
    other.push({
      ...first,
      event: last.event,
      sequence: last.sequence,
      data,
      policyCall: {
        sources,
        view: {
          ...finalView,
          summary,
          images,
          model: views.find(view => view.model)?.model
        }
      }
    });
  }
  return other.sort((a, b) => a.sequence - b.sequence);
}

// Policy evidence is a reading view; raw protocol fields remain in developer details.
function policyVector(buffer, ref) {
  const bytes = new Uint8Array(buffer),
    view = new DataView(buffer);
  if (bytes.length < 10 || bytes[0] !== 147 || new TextDecoder().decode(bytes.slice(1, 6)) !== 'NUMPY') throw new Error('Invalid NumPy array');
  const version = bytes[6],
    offset = version === 1 ? 10 : 12;
  if (![1, 2, 3].includes(version) || bytes.length < offset) throw new Error('Unsupported NumPy version');
  const size = version === 1 ? view.getUint16(8, true) : view.getUint32(8, true);
  if (offset + size > bytes.length) throw new Error('Incomplete array header');
  const header = new TextDecoder().decode(bytes.slice(offset, offset + size));
  const dtype = header.match(/['"]descr['"]\s*:\s*['"]([<>|])([fiub])(\d+)['"]/);
  const shape = header.match(/['"]shape['"]\s*:\s*\(([^)]*)\)/);
  if (!dtype || !shape) throw new Error('Download to inspect this array type');
  const dims = shape[1].split(',').map(v => v.trim()).filter(Boolean).map(Number);
  if (dims.length > 1 || dims.some(v => !Number.isSafeInteger(v) || v < 0) || (dims[0] ?? 1) > 256) throw new Error('Download to inspect large arrays');
  if (ref.shape && JSON.stringify(dims) !== JSON.stringify(ref.shape)) throw new Error('Array shape mismatch');
  if (ref.dtype && ref.dtype !== dtype[1] + dtype[2] + dtype[3]) throw new Error('Array dtype mismatch');
  const count = dims[0] ?? 1,
    width = Number(dtype[3]),
    start = offset + size,
    little = dtype[1] !== '>';
  const methods = {
    f4: 'getFloat32',
    f8: 'getFloat64',
    i1: 'getInt8',
    i2: 'getInt16',
    i4: 'getInt32',
    u1: 'getUint8',
    u2: 'getUint16',
    u4: 'getUint32',
    b1: 'getUint8'
  };
  const method = methods[dtype[2] + width];
  if (!method) throw new Error('Download to inspect this array type');
  if (start + count * width !== bytes.length) throw new Error('Array data length mismatch');
  return Array.from({
    length: count
  }, (_, i) => view[method](start + i * width, little));
}

function renderPolicyContent(value, run, {
  label = 'Policy data',
  actions = false,
  operation = ''
} = {}) {
  const root = node('section', 'policy-content dialogue-section');
  root.append(node('h3', '', label));
  const names = {
    instruction: 'Task instruction',
    prompt: 'Task prompt',
    state: 'Robot state',
    observation: 'Observation',
    vision: 'Camera',
    images: 'Image',
    cam_head: 'Head camera',
    cam_left_wrist: 'Left wrist camera',
    cam_right_wrist: 'Right wrist camera',
    color: 'RGB image',
    depth: 'Depth',
    left_arm_joint_state: 'Left arm joints',
    right_arm_joint_state: 'Right arm joints',
    left_ee_joint_state: 'Left gripper',
    right_ee_joint_state: 'Right gripper',
    left_ee_pose: 'Left end-effector pose',
    right_ee_pose: 'Right end-effector pose',
    astra_meta: 'Observation metadata',
    step: 'Control step',
    actions: 'Action sequence',
    action: 'Action',
    status: 'Status',
    success: 'Succeeded',
    error: 'Error',
    error_type: 'Error type'
  };
  const readable = path => path.split('.').map(k => names[k] || k).join(' · ');
  const cache = new Map();
  async function read(ref) {
    const key = ref.artifact_ref + ':' + ref.sha256;
    if (!cache.has(key)) cache.set(key, (async () => {
      const response = await fetch(fileURL(run, ref.artifact_ref), {
        signal: AbortSignal.timeout(15000)
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      if (Number(response.headers.get('Content-Length')) > 4 * 1024 * 1024) throw new Error('Attachment exceeds 4 MiB');
      const bytes = await response.arrayBuffer();
      if (bytes.byteLength > 4 * 1024 * 1024) throw new Error('Attachment exceeds 4 MiB');
      if (ref.sha256 && crypto.subtle) {
        const digest = await crypto.subtle.digest('SHA-256', bytes);
        if ([...new Uint8Array(digest)].map(b => b.toString(16).padStart(2, '0')).join('') !== ref.sha256) throw new Error('Attachment checksum mismatch');
      }
      return bytes;
    })());
    return cache.get(key);
  }

  function link(parent, ref, title = 'Download original attachment') {
    const a = node('a', 'message-download', title);
    a.href = fileURL(run, ref.artifact_ref);
    parent.append(a);
  }

  function leaves(v, path = '', out = []) {
    if (v && typeof v === 'object' && !Array.isArray(v) && !v.artifact_ref && Object.keys(v).length) {
      for (const [key, child] of Object.entries(v))
        if (!protocolKeys.has(key)) leaves(child, path ? path + '.' + key : key, out);
    } else out.push([path, v]);
    return out;
  }

  function display(parent, v, title, compact = false) {
    if (v?.artifact_ref) {
      if (/\.(png|jpe?g|webp)$/i.test(v.artifact_ref)) {
        parent.append(imageTile({
          reference: v,
          label: title,
          encoding: 'raster'
        }, run));
        return;
      }
      if (v.encoding === 'json' || v.encoding === 'text' || v.encoding === 'ndarray') {
        const slot = node('div', 'policy-loading', 'Loading…');
        parent.append(slot);
        (async () => {
          try {
            const raw = await read(v);
            slot.className = 'policy-value';
            slot.replaceChildren();
            if (v.encoding === 'ndarray') {
              const values = policyVector(raw, v),
                numbers = node('span', 'policy-numbers policy-vector');
              numbers.title = '[' + values.map(String).join(', ') + ']';
              numbers.append(document.createTextNode('['));
              values.forEach((number, index) => numbers.append(node('span', 'policy-number', String(Number.isFinite(number) ? Number(number.toPrecision(6)) : number) + (index < values.length - 1 ? ', ' : ''))));
              numbers.append(document.createTextNode(']'));
              slot.append(numbers);
              link(slot, v, 'Download array');
            } else {
              const text = new TextDecoder().decode(raw);
              if (v.encoding === 'json') fields(slot, JSON.parse(text));
              else slot.append(node('pre', 'message-text', text));
            }
          } catch (error) {
            slot.className = 'policy-load-note';
            slot.replaceChildren(node('span', '', error.message + ' · '));
            link(slot, v);
          }
        })();
        return;
      }
      link(parent, v, 'Download attachment' + (v.shape ? ' · ' + v.shape.join(' × ') : ''));
      return;
    }
    if (Array.isArray(v) && v.some(x => x && typeof x === 'object')) {
      if (compact) {
        const details = node('details', 'policy-nested-sequence');
        details.append(node('summary', '', `${v.length} ${v.length === 1 ? 'record' : 'records'}`));
        let built = false;
        details.addEventListener('toggle', () => {
          if (!details.open || built) return;
          built = true;
          table(details, v);
        });
        parent.append(details);
      } else table(parent, v);
      return;
    }
    parent.append(node('pre', 'message-text policy-numbers', v === null ? 'Not provided' : typeof v === 'object' ? JSON.stringify(v) : String(v)));
  }

  function fields(parent, v) {
    if (v === null) {
      parent.append(node('p', 'muted', operation === 'reset' ? 'This reset has no data payload. See the call status above.' : 'No data provided for this call.'));
      return;
    }
    if (Array.isArray(v) || typeof v !== 'object' || v.artifact_ref) {
      display(parent, v, label);
      return;
    }
    const gallery = node('div', 'image-gallery detail-gallery');
    for (const [key, child] of leaves(v)) {
      if (child?.artifact_ref && /\.(png|jpe?g|webp)$/i.test(child.artifact_ref)) display(gallery, child, readable(key));
      else {
        const line = node('div', 'message-field');
        line.append(node('strong', '', readable(key) || label));
        const cell = node('div', 'policy-value');
        display(cell, child, readable(key));
        line.append(cell);
        parent.append(line);
      }
    }
    if (gallery.childElementCount) parent.append(gallery);
  }

  function table(parent, rows) {
    const maps = rows.map(row => new Map(leaves(row))),
      keys = [...new Set(maps.flatMap(m => [...m.keys()]))];
    const box = node('div', 'policy-sequence');
    parent.append(box);
    const note = actions ? `${rows.length} predicted actions. Indices refer to this prediction, not executed control steps.` : `${rows.length} records`;
    box.append(node('p', 'message-note', note));
    box.append(node('p', 'message-note', 'Previews use 6 significant digits. Hover or download for full precision.'));
    const controls = node('div', 'policy-pagination'),
      previous = node('button', 'secondary', 'Previous'),
      next = node('button', 'secondary', 'Next'),
      range = node('span');
    controls.append(previous, range, next);
    box.append(controls);
    const viewport = node('div', 'policy-table-scroll');
    viewport.tabIndex = 0;
    viewport.setAttribute('aria-label', `${actions ? 'Predicted action' : 'Recorded'} values. Scroll horizontally for more fields.`);
    box.append(viewport);
    let page = 0;

    function draw() {
      const start = page * 10,
        end = Math.min(start + 10, rows.length),
        t = node('table', 'policy-table'),
        head = node('thead'),
        tr = node('tr');
      // Reserve a readable width for every field, including nested record tables.
      t.style.setProperty('--policy-columns', keys.length);
      tr.append(node('th', '', actions ? 'Prediction index' : 'Index'));
      for (const key of keys) tr.append(node('th', '', readable(key) || 'Value'));
      head.append(tr);
      t.append(head);
      const body = node('tbody');
      for (let i = start; i < end; i++) {
        const row = node('tr');
        row.append(node('th', '', String(i + 1)));
        for (const key of keys) {
          const cell = node('td');
          if (maps[i].has(key)) display(cell, maps[i].get(key), readable(key), true);
          else cell.append(node('span', '', '—'));
          row.append(cell);
        }
        body.append(row);
      }
      t.append(body);
      viewport.replaceChildren(t);
      range.textContent = rows.length ? `${start+1}–${end} / ${rows.length}` : '0 / 0';
      previous.disabled = page === 0;
      next.disabled = end >= rows.length;
    }
    previous.addEventListener('click', () => {
      page--;
      draw();
    });
    next.addEventListener('click', () => {
      page++;
      draw();
    });
    draw();
  }
  async function load(v, parent, seen = new Set()) {
    if (v?.artifact_ref && v.encoding === 'json') {
      if (seen.has(v.artifact_ref)) throw new Error('Circular attachment reference');
      seen.add(v.artifact_ref);
      await load(JSON.parse(new TextDecoder().decode(await read(v))), parent, seen);
    } else if (actions && Array.isArray(v)) table(parent, v);
    else fields(parent, v);
  }
  const body = node('div', 'policy-loading', 'Loading…');
  root.append(body);
  (async () => {
    try {
      const content = node('div');
      await load(value, content);
      body.className = 'policy-body';
      body.replaceChildren(content);
    } catch (error) {
      body.className = 'policy-load-note';
      body.replaceChildren(node('p', '', error.message));
      if (value?.artifact_ref) link(body, value);
    }
  })();
  return root;
}
