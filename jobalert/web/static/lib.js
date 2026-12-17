// Small helpers every screen uses: building elements, talking to Job Alert, dates, messages.
export function h(tag, props, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'value' || k === 'checked' || k === 'disabled' || k === 'selected') el[k] = v;
    else if (k === 'class') el.className = v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  add(el, children);
  return el;
}
function add(el, children) {
  for (const c of children) {
    if (Array.isArray(c)) add(el, c);
    else if (c !== null && c !== undefined && c !== false) el.append(c);
  }
}
export const fill = (el, ...children) => { el.replaceChildren(); add(el, children); return el; };
export const wait = (ms) => new Promise((r) => setTimeout(r, ms));
let ids = 0;
export const newId = () => `f${++ids}`;

// ---- talking to Job Alert. The server stops when unused and restarts on the next request, so a
// request that can't connect is quietly tried again; a new server has a new token.
let token = '';
export const session = { version: '', changed: false };
export async function startSession() {
  const s = await (await request('/session')).json();
  token = s.token;
  if (session.version && session.version !== s.version) session.changed = true;
  session.version = session.version || s.version;
}
async function request(url, options, tries = 6) {
  for (let i = 0; ; i++) {
    try { return await fetch(url, options); } catch (e) {
      if (i + 1 >= tries) throw new Error('Job Alert isn\'t answering. Open Job Alert again (Mac: Command + Space, then type Job Alert; Linux: app menu).');
      await wait(400 * 2 ** i);
    }
  }
}
async function call(url, options, tries) {
  for (let again = false; ; again = true) {
    const r = await request(url, { ...options, headers: { 'X-Job-Alert-Token': token } }, tries);
    if (r.status === 403 && !again) { await startSession(); continue; }
    const type = r.headers.get('Content-Type') || '';
    if (r.ok) return type.startsWith('application/json') ? r.json() : r.text();
    let message = 'Something went wrong in Job Alert.';
    try { message = (await r.json()).error || message; } catch (e) { /* keep it */ }
    throw new Error(message);
  }
}
export const get = (name, args) => call(`/api/${name}${args ? `?${new URLSearchParams(args)}` : ''}`, {});
export const post = (name, args = {}) => call(`/api/${name}`, { method: 'POST', body: JSON.stringify(args) }, ['send_test', 'uninstall'].includes(name) ? 1 : 6);

// ---- dates
const time = (d) => d.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' });
export const day = (d) => {
  const opts = { day: 'numeric', month: 'short' };
  if (d.getFullYear() !== new Date().getFullYear()) opts.year = 'numeric';
  return d.toLocaleDateString('en-GB', opts);
};
export const dateOf = (text) => new Date(text.length === 10 ? `${text}T12:00:00` : text);
export const shortDay = (text) => text ? day(dateOf(text)) : '—';
export const fullDay = (text) => text ? dateOf(text).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : '—';
export function when(text) {
  if (!text) return '—';
  const d = dateOf(text), today = new Date(), yesterday = new Date(Date.now() - 864e5);
  if (d.toDateString() === new Date(Date.now() + 864e5).toDateString()) return `tomorrow ${time(d)}`;
  if (d.toDateString() === today.toDateString()) return `Today ${time(d)}`;
  if (d.toDateString() === yesterday.toDateString()) return `Yesterday ${time(d)}`;
  return `${day(d)}, ${time(d)}`;
}
export function dayOnly(text) {
  if (!text) return '—';
  const d = dateOf(text);
  if (d.toDateString() === new Date().toDateString()) return 'Today';
  if (d.toDateString() === new Date(Date.now() - 864e5).toDateString()) return 'Yesterday';
  return day(d);
}
export function ago(text) {
  if (!text) return '';
  const m = Math.round((Date.now() - dateOf(text)) / 60000);
  if (m < 1) return 'just now';
  if (m < 60) return `${m} min ago`;
  if (m < 48 * 60) return `${Math.round(m / 60)} hr ago`;
  return `${Math.round(m / 1440)} days ago`;
}
export const plural = (n, one, many) => `${n.toLocaleString('en-US')} ${n === 1 ? one : many || `${one}s`}`;

// ---- messages
// Messages go by themselves after 30 s, or when closed with × (or Dismiss all). One being pointed at or
// tabbed into waits. Newest at the bottom; too many to fit: the stack scrolls.
const TOAST_MS = 30000;
export function toast(message, action, run) {
  const box = document.getElementById('toast');
  const list = box.querySelector('.toasts') || box.appendChild(h('div', { class: 'toasts' }));
  let timer;
  const stay = () => clearTimeout(timer);
  const close = () => { stay(); item.remove(); tidy(); };
  const leave = () => { stay(); timer = setTimeout(close, TOAST_MS); };
  const item = h('div', { class: 'toast', onmouseenter: stay, onmouseleave: leave, onfocusin: stay, onfocusout: leave }, h('span', {}, message),
    action && h('button', { class: 'link', onclick: () => { close(); run(); } }, action),
    h('button', { class: 'close', 'aria-label': 'Close message', title: 'Close', onclick: close }, '×'));
  list.append(item);
  leave();
  tidy();
  list.scrollTop = list.scrollHeight;
}
function tidy() {
  const box = document.getElementById('toast');
  const list = box.querySelector('.toasts');
  const many = list && list.children.length > 1;
  let all = box.querySelector('.dismiss-all');
  if (many && !all) box.append(h('button', { class: 'dismiss-all', onclick: () => fill(box) }, 'Dismiss all'));
  if (!many && all) all.remove();
  if (list && !list.children.length) fill(box);
}
export const oops = (e) => toast(e.message || String(e));

// A button that shows it's working and reports problems.
// props.busy: the label while it runs ("Asking GitHub…"). Without it, a spinner shows once it
// takes longer than a moment, so a greyed-out button never looks stuck.
export function button(label, run, props = {}) {
  const { busy, ...rest } = props;
  const b = h('button', { type: 'button', ...rest, onclick: async () => {
    if (b.disabled) return;
    b.disabled = true;
    const was = b.textContent;
    const slow = setTimeout(() => { b.setAttribute('aria-busy', 'true'); if (busy) b.textContent = busy; else b.classList.add('busy'); }, 300);
    try { await run(b); } catch (e) { oops(e); } finally {
      clearTimeout(slow);
      if (b.getAttribute('aria-busy')) { b.removeAttribute('aria-busy'); b.classList.remove('busy'); if (busy && b.textContent === busy) b.textContent = was; }
      b.disabled = false;
    }
  } }, label);
  return b;
}
export function ask({ title, body, yes, no = 'Cancel', danger }) {
  return new Promise((done) => {
    const d = h('dialog', { 'aria-labelledby': 'dlg' }, h('div', { class: 'stack' }, h('h1', { id: 'dlg' }, title), body,
      h('div', { class: 'row' }, h('button', { class: danger ? 'danger' : 'primary', onclick: () => d.close('yes') }, yes),
        no && h('button', { onclick: () => d.close('') }, no))));
    d.addEventListener('close', () => { d.remove(); done(d.returnValue === 'yes'); });
    document.body.append(d);
    d.showModal();
  });
}
export function banner(kind, text, link) { return h('div', { class: `banner ${kind}`, role: kind === 'bad' ? 'alert' : undefined }, h('span', {}, text), link); }
export function bar(share, label) {
  const inner = h('div'), pct = Math.round(share * 100);
  inner.style.width = `${pct}%`;
  return h('div', { class: 'bar', role: 'progressbar', 'aria-label': label, 'aria-valuenow': pct, 'aria-valuemin': 0, 'aria-valuemax': 100 }, inner);
}
export function outside(href, text, props = {}) {
  if (!/^https?:\/\//.test(href || '')) return h('span', {}, text);
  return h('a', { href, target: '_blank', rel: 'noreferrer noopener', ...props }, text, h('span', { class: 'hidden' }, ' (opens in a new tab)'));
}
export function tabs(label, list, current, pick) {
  return h('div', { class: 'tabs', role: 'tablist', 'aria-label': label }, list.map(([id, text]) =>
    h('button', { role: 'tab', type: 'button', 'aria-selected': String(id === current), tabindex: id === current ? 0 : -1, 'data-tab': id,
      onclick: () => pick(id), onkeydown: (e) => {
        const i = list.findIndex((t) => t[0] === id) + (e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0);
        if (list[i] && list[i][0] !== id) { pick(list[i][0]); document.querySelector(`[data-tab="${list[i][0]}"]`)?.focus(); }
      } }, text)));
}
export function radios(name, options, value, change) {
  const n = newId();
  return options.map(([id, text, more]) => h('label', { class: 'opt' },
    h('input', { type: 'radio', name: n, checked: id === value, onchange: () => change(id) }), h('span', {}, text, more && h('span', { class: 'muted' }, more))));
}
export function check(text, value, change) {
  return h('label', { class: 'opt' }, h('input', { type: 'checkbox', checked: value, onchange: (e) => change(e.target.checked) }), h('span', {}, text));
}
export function select(options, value, change, props = {}) {
  const s = h('select', { ...props, onchange: () => change(options[s.selectedIndex][0]) },
    options.map(([id, text]) => h('option', { selected: id === value }, text)));
  return s;
}
export async function copy(text) {
  try { await navigator.clipboard.writeText(text); } catch (e) {
    const t = h('textarea', { value: text });
    document.body.append(t); t.select(); document.execCommand('copy'); t.remove();
  }
}
export function download(name, text, type) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  h('a', { href: url, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

// ---- sortable tables
// cols: [{ label, key: (row) => value, first: 'asc' | 'desc' }]; a column without key can't be sorted.
// state: { by: label | '', dir: 'asc' | 'desc' }, kept by the screen. by '' keeps the list's own order.
export function sortHead(cols, state, redraw) {
  return h('thead', {}, h('tr', {}, cols.map((c) => {
    if (!c.key) return h('th', { scope: 'col' }, c.hidden ? h('span', { class: 'hidden' }, c.label) : c.label);
    const on = state.by === c.label;
    const next = on ? (state.dir === 'asc' ? 'desc' : 'asc') : c.first || 'asc';
    return h('th', { scope: 'col', 'aria-sort': on ? (state.dir === 'asc' ? 'ascending' : 'descending') : 'none' },
      h('button', { type: 'button', class: `sort${on ? ' on' : ''}`, 'data-sort': c.label,
        title: `Sort by ${c.label.toLowerCase()}, ${next === 'asc' ? (c.ascText || 'A to Z') : (c.descText || 'Z to A')}`,
        onclick: () => { Object.assign(state, { by: c.label, dir: next }); redraw(); document.querySelector(`button[data-sort="${CSS.escape(c.label)}"]`)?.focus(); } },
        c.label, h('span', { class: 'arrows', 'aria-hidden': 'true' }, on ? (state.dir === 'asc' ? '▲' : '▼') : '↕')));
  })));
}
export function sortRows(rows, cols, state) {
  const c = cols.find((x) => x.label === state.by && x.key);
  if (!c) return rows;
  const empty = (v) => v === '' || v === null || v === undefined;
  const sign = state.dir === 'desc' ? -1 : 1;
  return rows.map((r, i) => [r, c.key(r), i]).sort(([, a, i], [, b, j]) => {
    if (empty(a) || empty(b)) return empty(a) - empty(b) || i - j;        // blanks always last
    const d = typeof a === 'number' && typeof b === 'number' ? a - b : String(a).localeCompare(String(b), 'en', { numeric: true, sensitivity: 'base' });
    return d * sign || i - j;
  }).map(([r]) => r);
}

// ---- info pop-ups: an ⓘ that opens on hover, keyboard focus or click; Esc or a click elsewhere closes it.
// content(close) returns the pop-up's children; it may redraw itself (e.g. a "More…" link).
let openInfo = null;
export function info(label, content) {
  const btn = h('button', { type: 'button', class: 'info', 'aria-label': label, 'aria-expanded': 'false' }, 'ⓘ');
  let pop = null, pinned = false, leave, redrawing = false, quiet = false;
  const place = () => {
    const r = btn.getBoundingClientRect(), w = Math.min(340, innerWidth - 16);
    pop.style.width = `${w}px`;
    pop.style.left = `${Math.max(8, Math.min(r.left - 12, innerWidth - w - 8))}px`;
    const below = r.bottom + 6, height = pop.offsetHeight;
    const top = below + height <= innerHeight - 8 ? below : r.top - height - 6 >= 8 ? r.top - height - 6 : Math.max(8, innerHeight - height - 8);
    pop.style.top = `${top}px`;
  };
  const draw = () => {
    const inside = pop.contains(document.activeElement);
    redrawing = true;
    fill(pop, content(close, draw));
    if (inside) pop.focus();           // the focused "More…" is gone: keep focus in the pop-up
    redrawing = false;
    place();
  };
  const open = () => {
    clearTimeout(leave);
    if (pop) return;
    if (openInfo) openInfo();
    pop = h('div', { class: 'infopop', role: 'dialog', 'aria-label': label, tabindex: -1, onmouseenter: () => clearTimeout(leave), onmouseleave: later,
      onfocusout: () => setTimeout(() => { if (pop && !redrawing && !pop.contains(document.activeElement) && document.activeElement !== btn) close(); }, 0) });
    btn.after(pop);                    // right after the ⓘ, so Tab moves into it
    draw();
    btn.setAttribute('aria-expanded', 'true');
    openInfo = close;
    addEventListener('keydown', esc);
    addEventListener('mousedown', outside_, true);
    addEventListener('scroll', follow, true);
  };
  function close() {
    if (!pop) return;
    pop.remove(); pop = null; pinned = false;
    btn.setAttribute('aria-expanded', 'false');
    if (openInfo === close) openInfo = null;
    removeEventListener('keydown', esc);
    removeEventListener('mousedown', outside_, true);
    removeEventListener('scroll', follow, true);
  }
  function follow() { if (!pop) return; if (!btn.isConnected) close(); else place(); }
  function later() { if (!pinned) leave = setTimeout(() => { if (!pop?.contains(document.activeElement)) close(); }, 250); }
  function esc(e) { if (e.key === 'Escape') { close(); quiet = true; btn.focus(); quiet = false; } }
  function outside_(e) { if (pop && !pop.contains(e.target) && e.target !== btn) close(); }
  btn.addEventListener('mouseenter', open);
  btn.addEventListener('mouseleave', later);
  btn.addEventListener('focus', () => { if (!quiet) open(); });
  btn.addEventListener('blur', () => setTimeout(() => { if (pop && !pop.contains(document.activeElement) && !pinned) close(); }, 0));
  btn.addEventListener('click', () => { if (pop && pinned) { close(); return; } open(); pinned = true; });
  return btn;
}
