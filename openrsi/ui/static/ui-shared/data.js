// Read-only data adapters shared by the independently versioned dashboards.
// Keep source identity and recorded outcomes; never synthesize missing evidence.
export const METHODS = [{
    id: 'robo_probe',
    label: 'RoboProbe'
}, {
    id: 'robo_icl',
    label: 'RoboICL'
}, {
    id: 'pyrua_lean',
    label: 'PyRUA-Lean'
}, {
    id: 'hexa_shell',
    label: 'HexaShell'
}, {
    id: 'harness_vla',
    label: 'HarnessVLA'
}, {
    id: 'emerge_policy',
    label: 'EMERGE-Policy'
}, {
    id: 'spotter',
    label: 'Spotter'
}, {
    id: 'embodied_evo',
    label: 'EmbodiedEVO'
}, ];

const aliases = {
    roboprobe: 'robo_probe',
    robo_probe: 'robo_probe',
    roboicl: 'robo_icl',
    robo_icl: 'robo_icl',
    icl: 'robo_icl',
    pyrualean: 'pyrua_lean',
    pyrua_lean: 'pyrua_lean',
    hexashell: 'hexa_shell',
    hexa_shell: 'hexa_shell',
    harnessvla: 'harness_vla',
    harness_vla: 'harness_vla',
    rpent: 'harness_vla',
    emerge: 'emerge_policy',
    emerge_policy: 'emerge_policy',
    spotter: 'spotter',
    window_supervision: 'spotter',
    supervised_policy: 'spotter',
    embodiedevo: 'embodied_evo',
    embodied_evo: 'embodied_evo',
};

export function methodOf(manifest = {}) {
    const source = manifest.experiment?.method ?? manifest.method;
    const value = typeof source === 'object' && source !== null ? source.name : source;
    if (typeof value !== 'string' || !value.trim()) return {
        id: '',
        label: 'Method not recorded'
    };
    const key = value.trim().toLowerCase().replace(/[\s-]+/g, '_');
    const id = aliases[key] || key;
    return METHODS.find(method => method.id === id) || {
        id,
        label: value === 'direct' ? 'Direct' : value
    };
}

export const methodLabel = manifest => methodOf(manifest).label;
export function taskTitle(manifest = {}) {
    const task = manifest.experiment?.task;
    if (typeof task !== 'string' || !task.trim()) return manifest.name || 'Untitled experiment';
    const title = task.replace(/_+/g, ' ').replace(/\s+/g, ' ').trim();
    return title.charAt(0).toUpperCase() + title.slice(1);
}

export function benchmarkName(manifest = {}) {
    const value = typeof manifest === 'string' ? manifest : manifest.experiment?.benchmark;
    if (typeof value !== 'string') return '';
    return ({
        robodojo: 'RoboDojo',
        robocasa: 'RoboCasa',
        robocasa365: 'RoboCasa365',
        robotwin: 'RoboTwin',
        libero: 'LIBERO'
    })[value.toLowerCase()] || value;
}

export function executionLabel(value) {
    return ({
        running: 'Running',
        completed: 'Finished',
        error: 'Execution error',
        budget_exhausted: 'Budget exhausted',
        interrupted: 'Interrupted',
        incomplete: 'Incomplete',
        not_started: 'Not started'
    })[value] || value || 'Awaiting records';
}

export function outcomeLabel(success, multiple = false) {
    return success === true ? (multiple ? 'At least one succeeded' : 'Succeeded') :
        success === false ? 'Unsuccessful' : 'Not evaluated';
}

export function formatDate(value) {
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? 'Date unavailable' : date.toLocaleString('en-US', {
        month: 'short',
        day: 'numeric',
        year: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
        hour12: false,
    });
}

export function duration(ms) {
    if (!Number.isFinite(ms) || ms < 0) return 'Duration not recorded';
    if (ms < 1000) return `${Math.round(ms)} ms`;
    if (ms < 60000) return `${(ms / 1000).toFixed(1)} s`;
    return `${Math.floor(ms / 60000)}m ${Math.round(ms % 60000 / 1000)}s`;
}

export function el(tag, className = '', text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
}

export async function api(path, params = {}) {
    const response = await fetch(path + '?' + new URLSearchParams(params), {
        signal: AbortSignal.timeout(15000),
    });
    const value = await response.json();
    if (!response.ok) throw new Error(value.error || `HTTP ${response.status}`);
    return value;
}

export function fileURL(run, path) {
    return '/api/file?' + new URLSearchParams({
        run,
        path
    });
}

export function imageURL(image, run) {
    const ref = image.reference || image;
    if (ref.robot_ref) return '/api/robot-image?' + new URLSearchParams({
        run,
        dataset: ref.robot_ref,
        frame: ref.frame,
        feature: ref.feature,
    });
    return '/api/image?' + new URLSearchParams({
        run,
        path: ref.artifact_ref,
        sha256: ref.sha256 || '',
        encoding: image.encoding || 'raster',
    });
}

export function collectAttachments(value) {
    const found = new Map();
    let budget = 10000;

    function walk(item, depth = 0) {
        if (--budget < 0 || depth > 20 || item === null || typeof item !== 'object') return;
        if (typeof item.artifact_ref === 'string') {
            found.set(item.artifact_ref, item);
            return;
        }
        for (const child of Object.values(item)) walk(child, depth + 1);
    }
    walk(value);
    return [...found.values()];
}

export function plainText(value) {
    if (value === null || value === undefined) return '';
    return typeof value === 'string' ? value : JSON.stringify(value, null, 2);
}

const readable = value => String(value).replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());

export function renderContent(value, run, options = {}) {
    const root = el('div', 'record-content');
    let budget = 300;
    const imageContexts = new Map(),
        boundImages = new WeakMap();
    const annotate = Array.isArray(options.imageContext);
    const identity = ref => typeof ref?.artifact_ref === 'string' ? JSON.stringify([ref.artifact_ref, ref.sha256 ?? null]) : null;
    for (const context of options.imageContext || []) {
        const key = identity(context.reference);
        if (key === null) continue;
        if (!imageContexts.has(key)) imageContexts.set(key, []);
        imageContexts.get(key).push(context);
    }
    let imageBudget = 10000;

    function bindImages(item, depth = 0) {
        if (--imageBudget < 0 || depth > 20 || !item || typeof item !== 'object') return;
        if (item.artifact_ref) {
            const context = imageContexts.get(identity(item))?.shift() || null;
            if (boundImages.has(item)) {
                const provenance = v => JSON.stringify([v?.source, v?.step, v?.current, v?.episode_id]);
                if (provenance(boundImages.get(item)) !== provenance(context)) boundImages.set(item, null);
            } else boundImages.set(item, context);
            return;
        }
        if (item.type === 'image' && item.data?.artifact_ref) {
            bindImages(item.data, depth + 1);
            return;
        }
        if (Array.isArray(item)) {
            for (const child of item) {
                if (imageBudget <= 0) break;
                bindImages(child, depth + 1);
            }
        } else
            for (const [key, child] of Object.entries(item)) {
                if (imageBudget <= 0) break;
                if (!['settings', 'schema', 'tools'].includes(key)) bindImages(child, depth + 1);
            }
    }
    if (annotate) bindImages(value);
    const truncated = new WeakSet();

    function limit(parent) {
        if (truncated.has(parent)) return;
        truncated.add(parent);
        parent.append(el('p', 'muted', 'Additional structured content is available in the source record.'));
    }

    function append(parent, item, title = '', depth = 0) {
        if (--budget < 0 || depth > 10) {
            limit(parent);
            return;
        }
        if (item === null || item === undefined) {
            parent.append(el('p', 'muted', 'Not recorded'));
            return;
        }
        if (typeof item !== 'object') {
            const text = plainText(item),
                pre = el('pre', 'record-text', text);
            if (text.length > 2200) {
                const details = el('details', 'record-expand');
                details.append(el('summary', '', `${title || 'Text'} · Show full content`), pre);
                parent.append(el('pre', 'record-text', text.slice(0, 1200) + '…'), details);
            } else parent.append(pre);
            return;
        }
        if (item.type === 'image' && item.data?.artifact_ref) {
            appendImage(parent, {
                reference: item.data,
                encoding: item.data.encoding === 'base64' ? 'raster' : 'base64'
            }, title);
            return;
        }
        if (item.artifact_ref || item.robot_ref) {
            if (item.robot_ref || /\.(png|jpe?g|webp)$/i.test(item.artifact_ref) || /^data:image\//.test(item.header || '')) {
                appendImage(parent, {
                    reference: item
                }, title);
            } else {
                const link = el('a', 'record-download', title || item.artifact_ref.split('/').at(-1));
                link.href = fileURL(run, item.artifact_ref);
                link.target = '_blank';
                link.rel = 'noopener';
                parent.append(link);
                if (['text', 'json'].includes(item.encoding) || /\.(json|txt)$/i.test(item.artifact_ref)) {
                    const preview = el('button', 'record-preview-button', 'Preview attachment');
                    const content = el('div', 'record-attachment-preview');
                    preview.type = 'button';
                    preview.setAttribute('aria-expanded', 'false');
                    preview.addEventListener('click', async () => {
                        preview.disabled = true;
                        preview.textContent = 'Loading attachment…';
                        try {
                            const response = await fetch(fileURL(run, item.artifact_ref), {
                                signal: AbortSignal.timeout(15000)
                            });
                            if (!response.ok) throw new Error(`HTTP ${response.status}`);
                            if (Number(response.headers.get('Content-Length')) > 4 * 1024 * 1024) throw new Error('Attachment exceeds the 4 MiB preview limit');
                            const bytes = await response.arrayBuffer();
                            if (bytes.byteLength > 4 * 1024 * 1024) throw new Error('Attachment exceeds the 4 MiB preview limit');
                            if (item.sha256) {
                                if (!globalThis.crypto?.subtle) throw new Error('Attachment verification is unavailable in this browser');
                                const digest = await crypto.subtle.digest('SHA-256', bytes);
                                const hex = [...new Uint8Array(digest)].map(byte => byte.toString(16).padStart(2, '0')).join('');
                                if (hex !== item.sha256) throw new Error('Attachment checksum mismatch');
                            }
                            const text = new TextDecoder().decode(bytes);
                            const value = item.encoding === 'json' || /\.json$/i.test(item.artifact_ref) ? JSON.parse(text) : text;
                            content.replaceChildren(renderContent(value, run));
                            preview.textContent = 'Attachment preview loaded';
                            preview.setAttribute('aria-expanded', 'true');
                        } catch (error) {
                            content.replaceChildren(el('p', 'muted', 'Could not preview: ' + error.message));
                            preview.disabled = false;
                            preview.textContent = 'Retry attachment preview';
                        }
                    });
                    parent.append(preview, content);
                }
            }
            return;
        }
        if (Array.isArray(item)) {
            if (!item.length) parent.append(el('p', 'muted', 'No entries recorded'));
            else if (item.every(v => typeof v !== 'object')) append(parent, plainText(item), title, depth + 1);
            else
                for (const child of item.slice(0, 100)) {
                    if (budget <= 0) {
                        limit(parent);
                        break;
                    }
                    append(parent, child, '', depth + 1);
                }
            return;
        }
        if (item.role && Object.hasOwn(item, 'content')) {
            const message = el('article', 'record-message');
            message.append(el('h4', '', readable(item.role)));
            append(message, item.content, '', depth + 1);
            parent.append(message);
            return;
        }
        if (['text', 'input_text', 'output_text'].includes(item.type) && typeof item.text === 'string') {
            append(parent, item.text, title, depth + 1);
            return;
        }
        for (const [key, child] of Object.entries(item)) {
            if (budget <= 0) {
                limit(parent);
                break;
            }
            const section = el('section', 'record-field');
            section.append(el('h4', '', readable(key)));
            append(section, child, readable(key), depth + 1);
            parent.append(section);
        }
    }

    function appendImage(parent, image, title) {
        const figure = el('figure', 'record-image'),
            img = el('img');
        const context = boundImages.get(image.reference);
        if (annotate) {
            title = context?.source === 'TRAIN' ? 'Expert demonstration' : context?.source === 'LIVE' ?
                context.current === true ? 'Current observation' : 'Episode history' : 'Source not recorded';
            if (['TRAIN', 'LIVE'].includes(context?.source) && Number.isInteger(context.step)) title += ` · step ${context.step}`;
        }
        img.src = imageURL(image, run);
        img.alt = title || 'Recorded image · Source not recorded';
        img.loading = 'lazy';
        img.addEventListener('error', () => {
            img.hidden = true;
            figure.append(el('p', 'muted', 'Recorded image unavailable'));
        }, {
            once: true
        });
        figure.append(img, el('figcaption', '', title || 'Recorded image · Source not recorded'));
        parent.append(figure);
    }
    append(root, value);
    return root;
}

export const viewOf = (store, event) => store.view(event);

export class RunStore extends EventTarget {
    constructor() {
        super();
        this.runs = [];
        this.root = '';
        this.key = null;
        this.episode = '';
        this.paused = false;
        this.connected = false;
        this.loading = false;
        this.listErrors = [];
        this._epoch = 0;
        this._timer = null;
        this._inflight = null;
        this._running = false;
        this._lastDiscovery = 0;
        this._clear();
    }

    _clear() {
        this.manifest = {};
        this.result = {};
        this.overallResult = {};
        this.episodes = [];
        this.events = [];
        this.presentations = new Map();
        this.dialogues = [];
        this.sessions = [];
        this.frames = [];
        this.cells = [];
        this.activity = [];
        this.methodState = {};
        this.media = [];
        this.counts = {};
        this.errors = [];
        this.error = '';
        this.truncated = false;
        this.eventTruncated = false;
        this.framesTruncated = false;
        this.more = false;
        this.cursor = '';
        this._llmCursor = '';
    }

    _emit(type = 'change') {
        this.dispatchEvent(new Event(type));
    }

    subscribe(callback) {
        this.addEventListener('change', callback);
        return () => this.removeEventListener('change', callback);
    }

    async discover() {
        try {
            const data = await api('/api/runs');
            this.runs = data.runs || [];
            this.root = data.root || '';
            this.listErrors = data.errors || [];
            this._lastDiscovery = Date.now();
            this.connected = true;
            this._emit('runs');
            return this.runs;
        } catch (error) {
            this.connected = false;
            this.error = error.message;
            this._emit();
            throw error;
        }
    }

    async select(key, episode = '') {
        const epoch = ++this._epoch;
        this.key = key;
        this.episode = episode;
        this._clear();
        this.loading = true;
        const known = this.runs.find(run => run.key === key);
        if (known) {
            this.manifest = known.manifest;
            this.result = known.result || {};
        }
        this._emit();
        await this.poll(true);
        if (epoch !== this._epoch) return;
        this.loading = false;
        this._emit();
        try {
            const media = await api('/api/media', {
                run: key
            });
            if (epoch !== this._epoch) return;
            this.media = media.files || [];
            this._emit();
        } catch (error) {
            if (epoch !== this._epoch) return;
            this.errors.push({
                error: 'Recordings: ' + error.message
            });
            this._emit();
        }
    }

    selectRun(key) {
        return this.select(key);
    }
    selectEpisode(episode) {
        return this.select(this.key, episode);
    }
    refresh() {
        return this.poll();
    }

    view(event) {
        if (event.interaction) return event.interaction;
        return this.presentations.get(event.event_id) || {
            title: event.data?.operation || event.event,
            summary: '',
            images: [],
            status: event.event === 'call.failed' ? 'Failed' : 'Record',
        };
    }

    async poll(force = false) {
        if (!this.key || (this.paused && !force) || this._inflight === this._epoch) return;
        const epoch = this._epoch,
            key = this.key;
        this._inflight = epoch;
        try {
            const params = {
                run: key,
                ...(this.episode ? {
                    episode: this.episode
                } : {})
            };
            const [snapshot, llm] = await Promise.all([
                api('/api/events', {
                    ...params,
                    ...(this.cursor ? {
                        cursor: this.cursor
                    } : {})
                }),
                api('/api/llm', {
                    ...params,
                    ...(this._llmCursor ? {
                        cursor: this._llmCursor
                    } : {})
                }),
            ]);
            if (epoch !== this._epoch || (this.paused && !force)) return;
            this.manifest = snapshot.manifest;
            this.overallResult = snapshot.result || {};
            this.episodes = snapshot.episodes || [];
            this.result = this.episode ? this.episodes.find(row => row.episode_id === this.episode) || {} : this.overallResult;
            this.cursor = snapshot.cursor;
            this.counts = snapshot.counts || {};
            this.more = Boolean(snapshot.more);
            this.methodState = snapshot.method_state || {};
            const errors = [...(snapshot.errors || []), ...(llm.errors || [])];
            this.errors = [...new Map([...this.errors, ...errors].map(error => [plainText(error), error])).values()].slice(-30);
            if (!llm.unchanged) {
                this._llmCursor = llm.cursor;
                this.dialogues = llm.items || [];
                this.sessions = llm.sessions || [];
                this.truncated = Boolean(llm.truncated);
            }
            for (const reset of snapshot.resets || []) {
                this.events = this.events.filter(row => row.category !== reset.category || row.episode_id !== reset.episode_id);
                if (reset.category === 'benchmark') this.frames = this.frames.filter(frame => frame.episode !== reset.episode_id);
            }
            for (const [id, view] of Object.entries(snapshot.presentations || {})) this.presentations.set(id, view);
            const events = new Map(this.events.map(event => [`${event.episode_id}:${event.event_id}`, event]));
            const frames = new Map(this.frames.map(frame => [frame.id, frame]));
            for (const event of snapshot.events || []) {
                events.set(`${event.episode_id}:${event.event_id}`, event);
                const view = this.view(event);
                for (const observation of view.observations || (view.observation ? [view] : [])) {
                    if (!observation.images?.length) continue;
                    const id = `${event.episode_id}:${observation.step}`;
                    frames.set(id, {
                        id,
                        episode: event.episode_id,
                        step: observation.step,
                        event,
                        images: observation.images
                    });
                }
            }
            const sorted = [...events.values()].sort((a, b) => a.sequence - b.sequence);
            this.eventTruncated ||= ['llm', 'policy', 'benchmark', 'runtime'].some(category => sorted.filter(event => event.category === category).length > 600);
            this.events = ['llm', 'policy', 'benchmark', 'runtime'].flatMap(category => sorted.filter(event => event.category === category).slice(-600)).sort((a, b) => a.sequence - b.sequence);
            this.framesTruncated ||= frames.size > 500;
            this.frames = [...frames.values()].sort((a, b) => a.event.sequence - b.event.sequence).slice(-500);
            // Retain presentations used by the bounded event/frame windows only.
            const ids = new Set([...this.events.map(event => event.event_id), ...this.frames.map(frame => frame.event.event_id)]);
            for (const id of this.presentations.keys())
                if (!ids.has(id)) this.presentations.delete(id);
            this.cells = typeof globalThis.collectCellExecutions === 'function' ? globalThis.collectCellExecutions(
                this.events.filter(row => row.category === 'runtime'),
                this.events.filter(row => row.category === 'benchmark'),
                this.dialogues, event => this.view(event),
            ) : [];
            this.activity = buildActivity(this);
            const known = this.runs.find(run => run.key === key);
            if (known) known.result = this.overallResult;
            this.connected = true;
            this.error = '';
            this._emit();
        } catch (error) {
            if (epoch !== this._epoch) return;
            this.connected = false;
            this.error = error.message;
            this._emit();
        } finally {
            if (this._inflight === epoch) this._inflight = null;
        }
    }

    setPaused(value) {
        this.paused = Boolean(value);
        this._emit();
        if (!this.paused) void this.poll();
    }

    start() {
        if (this._running) return;
        this._running = true;
        const tick = async () => {
            if (!this._running) return;
            await this.poll();
            if (!this.paused && Date.now() - this._lastDiscovery > 15000) {
                try {
                    await this.discover();
                } catch {
                    /* surfaced in store.error */ }
            }
            if (this._running) this._timer = setTimeout(tick, this.more && !this.paused && this.connected ? 120 : 1000);
        };
        void tick();
    }

    stop() {
        this._running = false;
        clearTimeout(this._timer);
        ++this._epoch;
    }
}

export function buildActivity(store) {
    const items = [],
        grouped = new Map(),
        cellEvents = new Map(store.cells.map(cell => [cell.event.event_id, cell]));
    for (const raw of store.dialogues) {
        const view = raw.interaction;
        items.push({
            id: `model:${raw.episode_id}:${raw.event_id}`,
            type: 'model',
            category: 'llm',
            title: (view.turn != null ? `Call ${view.turn} · ` : '') + (view.title || 'Model interaction'),
            summary: [view.model, view.role].filter(Boolean).join(' · '),
            status: view.status,
            role: raw.role,
            timestamp: raw.timestamp,
            sequence: raw.sequence,
            episode: raw.episode_id,
            step: view.step ?? view.control_step ?? null,
            raw,
            view,
            interaction: view,
            images: [...(view.input_images || []), ...(view.output_images || []), ...(view.feedback_images || [])],
            attachments: collectAttachments(view),
        });
    }
    for (const raw of store.events) {
        if (raw.category === 'llm') continue;
        const view = store.view(raw),
            cell = cellEvents.get(raw.event_id);
        if (raw.event === 'code_policy.primitives' && store.cells.some(c => c.episode === raw.episode_id && c.number === raw.data?.cell)) continue;
        const key = raw.operation_id && ['call.started', 'call.completed', 'call.failed'].includes(raw.event) ?
            `${raw.episode_id}:${raw.category}:${raw.operation_id}` : `${raw.episode_id}:${raw.event_id}`;
        const type = cell ? 'cell' : raw.category === 'policy' ? 'policy' : raw.category === 'benchmark' ? 'robot' : 'runtime';
        const existing = grouped.get(key);
        const item = {
            id: `${type}:${key}`,
            type,
            category: raw.category,
            title: cell ? `Python cell ${cell.number ?? ''}`.trim() : view.title,
            summary: view.summary || '',
            status: cell ? cell.status : view.status,
            role: raw.role,
            timestamp: existing?.timestamp || raw.timestamp,
            sequence: existing?.sequence ?? raw.sequence,
            episode: raw.episode_id,
            step: view.step ?? cell?.after ?? null,
            raw,
            view,
            ...(cell ? {
                cell
            } : {}),
            images: view.images || [],
            attachments: collectAttachments(raw.data),
            sources: [...(existing?.sources || []), raw],
            operationId: raw.operation_id,
            parentOperationId: raw.parent_operation_id,
        };
        if (existing) {
            item.attachments = collectAttachments(item.sources);
            item.images = [...existing.images, ...item.images];
        }
        grouped.set(key, item);
    }
    items.push(...grouped.values());
    return items.sort((a, b) => a.sequence - b.sequence);
}
