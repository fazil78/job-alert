// Starts the app: the header, which screen is shown, banners, and keeping a long-open tab fresh.
import { h, fill, get, post, ago, toast, oops, banner, plural, ask, startSession, session, button } from './lib.js';
import { checkEnded, quietResult, jobs, job, companies, yourself, activity } from './screens.js';
import { settings, edit, updateBox } from './settings.js';
import { setup, replaceToken, switchGithub, switchLocal } from './setup.js';

const root = document.getElementById('app');
const NAV = [['jobs', 'Jobs'], ['companies', 'Companies'], ['yourself', 'Check yourself'], ['activity', 'Activity'], ['settings', 'Settings']];
let from = '';
let leaving = null, header, main, timer, github = null, loadedAt = 0, current = '', stopped = false, drawing = 0;

const ctx = {
  state: null, typing: false, behind: false,
  title: (t) => { document.title = `${t} · Job Alert`; },
  leave: (run) => { leaving = run; },
  stop: () => { stopped = true; clearTimeout(timer); },
  forgetGithub: () => { github = null; },
  async refreshState() { ctx.state = await get('state'); drawHeader(); watch(); },
  async refresh() { await ctx.refreshState(); await draw(false); },
  banners() {
    const s = ctx.state, out = [], box = h('div', { class: 'stack' });
    if (s.paused) out.push(banner('', 'Job Alert is paused. No checks run and no emails are sent.', h('a', { href: '#/settings' }, 'Resume in Settings')));
    if (s.sync_problem) out.push(banner('', s.sync_problem, h('a', { href: '#/activity' }, 'Activity')));
    if (s.broken.length) out.push(banner('', `${plural(s.broken.length, 'company', 'companies')} couldn't be checked for 3 days.`, h('a', { href: '#/companies' }, 'See companies')));
    if (s.unread.length) out.push(banner('', `${s.unread.length === 1 ? '1 company hasn\'t' : `${s.unread.length} companies haven't`} been read for 3 days, so new jobs there are missed. The job sites say this computer sends too many requests. If you use a VPN, turn it off, then press Check now in Activity.`, h('a', { href: '#/activity' }, 'Activity')));
    if (s.update.needed) out.push(banner('', 'Another of your computers has a newer Job Alert that changed how your data is saved. This computer won’t check for jobs until it’s updated.', h('a', { href: '#/settings' }, 'Update')));
    else if (s.update.behind) out.push(banner('info', `This computer is on Job Alert ${s.version}. Another of your computers is on ${s.update.behind}.`, h('a', { href: '#/settings' }, 'Update')));
    if (s.update.state === 'failed') out.push(banner('', s.update.message, h('a', { href: '#/settings' }, 'Settings')));
    else if (s.update.available && !s.update.needed && !s.update.behind) out.push(banner('info', 'A new version of Job Alert is available.', h('a', { href: '#/settings' }, 'Update')));
    fill(box, out);
    if (ctx.behind) box.append(banner('', 'GitHub couldn\'t be reached, so jobs from your latest emails may be missing here. Press Sync when you\'re online.'));
    if (s.storage === 'github') (github ||= get('github_status')).then((g) => { for (const m of g.messages) box.prepend(banner('', m, h('a', { href: /token/i.test(m) ? '#/replace-token' : '#/activity' }, /token/i.test(m) ? 'Renew token' : 'Activity'))); }).catch(() => { github = null; });
    return box;
  },
};

function drawHeader() {
  const s = ctx.state, name = current.split('/')[0] === 'job' ? 'jobs' : current.split('/')[0];
  const inSetup = !s.setup.done;
  const status = s.check.running ? `Checking${s.check.total ? ` ${s.check.done} of ${s.check.total}` : '…'}` : s.storage === 'github' ? (s.synced ? `Synced ${ago(s.synced)}` : '') : 'Kept on this computer';
  fill(header, h('span', { class: 'brand' }, 'Job Alert'),
    !inSetup && h('nav', { 'aria-label': 'Main' }, NAV.map(([id, t]) => h('a', { href: `#/${id}`, 'aria-current': id === name ? 'page' : undefined }, t, id === 'yourself' && s.due > 0 && h('span', { class: 'count', title: `${s.due} due` }, String(s.due), h('span', { class: 'hidden' }, ' due'))))),
    h('div', { class: 'right' }, !inSetup && h('span', { class: 'muted s13' }, status), session.changed && h('button', { class: 'primary', onclick: () => location.reload() }, 'Job Alert was updated: reload'),
      !inSetup && s.storage === 'github' && button('Sync', async (b) => { b.textContent = 'Syncing…'; try { await post('sync'); ctx.behind = false; toast('Synced.'); } finally { b.textContent = 'Sync'; } await ctx.refresh(); })));
}

// while something is running, look again every few seconds
function watch() {
  clearTimeout(timer);
  if (stopped) return;
  const s = ctx.state, busy = s.check.running || s.rescore.running || s.quiet.running || s.update.state === 'running';
  if (!busy || document.hidden) return;
  timer = setTimeout(async () => {
    const before = [s.check.running, s.rescore.running, s.quiet.running, s.update.state].join();
    try {
      if (s.update.state === 'running') await startSession();          // the update restarted Job Alert: is this page now the old one?
      await ctx.refreshState();
      document.getElementById('updates')?.replaceWith(updateBox(ctx));  // even if the rest can't be redrawn now (someone is typing)
      const now = ctx.state, after = [now.check.running, now.rescore.running, now.quiet.running, now.update.state].join();
      if (s.check.running && !now.check.running) { const m = checkEnded(s.check, now); if (m) toast(m); }
      if (s.quiet.running && !now.quiet.running && now.quiet.names?.length) toast(quietResult(now.quiet));   // Re-check: Activity keeps the record
      if (after !== before || ['activity', 'companies'].includes(current) && (now.check.running || now.quiet.running)) await quietly();
    } catch (e) { timer = setTimeout(watch, 5000); }
  }, 4000);
}

// redraw without disturbing someone who is typing or choosing
async function quietly() {
  const a = document.activeElement;
  if (ctx.typing || document.querySelector('dialog[open], details[open]') || a && ['INPUT', 'TEXTAREA', 'SELECT'].includes(a.tagName) && main.contains(a)) return;
  if (/^(setup|switch|replace|settings\/)/.test(current)) return;
  const y = scrollY, tab = document.activeElement?.getAttribute?.('data-tab');
  await draw(false);
  scrollTo(0, y);
  if (tab) document.querySelector(`[data-tab="${tab}"]`)?.focus({ preventScroll: true });
}

async function draw(fresh) {
  const mine = ++drawing;
  let [name, ...rest] = location.hash.replace(/^#\/?/, '').split('/');
  const inSetup = !ctx.state.setup.done;
  if (inSetup && name !== 'setup') [name, rest] = ['setup', []];
  else if (!name) [name, rest] = ['jobs', []];
  else if (!inSetup && name === 'setup' && !rest.length) [name, rest] = ['jobs', []];
  const here = `#/${[name, ...rest].join('/')}`;
  if (location.hash !== here) { history.replaceState(null, '', here); from = here; }
  current = [name, ...rest].join('/');
  drawHeader();
  const target = h('main', {});          // drawn aside, then shown at once
  const arg = rest.join('/');
  try {
    await ({ jobs: () => jobs(target, ctx), job: () => job(target, ctx, decodeURIComponent(arg)), companies: () => companies(target, ctx), yourself: () => yourself(target, ctx), activity: () => activity(target, ctx),
      settings: () => arg ? edit(target, ctx, arg === 'fit' ? 'fit' : 'search') : settings(target, ctx), setup: () => setup(target, ctx, arg), 'replace-token': () => replaceToken(target, ctx),
      'switch-github': () => switchGithub(target, ctx), 'switch-local': () => switchLocal(target, ctx) }[name] || (() => jobs(target, ctx)))();
  } catch (e) {
    fill(target, h('h1', { tabindex: -1 }, 'That didn\'t load'), banner('bad', e.message), h('div', {}, h('button', { onclick: () => location.reload() }, 'Try again')));
  }
  if (mine !== drawing) return;
  main.replaceWith(target);
  main = target;
  loadedAt = Date.now();
  if (fresh) { scrollTo(0, 0); main.querySelector('h1')?.focus({ preventScroll: true }); }
}

async function moved() {
  if (location.hash === from) return;
  if (leaving) {
    const question = await leaving();
    if (question?.title && !await ask(question)) { history.pushState(null, '', from); return; }
  }
  leaving = null; ctx.typing = false; from = location.hash;
  try { await ctx.refreshState(); } catch (e) { oops(e); }
  await draw(true);
}

// a tab left open: look again when it's looked at again
async function back() {
  if (document.hidden || stopped || Date.now() - loadedAt < 20000) return;
  loadedAt = Date.now();
  try { await startSession(); await ctx.refreshState(); await quietly(); await bringIn(); } catch (e) { /* tried again next time */ }
}

// what GitHub has and this computer doesn't: jobs its own check found and emailed, changes from other computers
async function bringIn() {
  const s = ctx.state;
  if (!s.setup.done || s.storage !== 'github' || Date.now() - new Date(s.synced || 0) < 3e5) return;
  try { await post('sync'); ctx.behind = false; await ctx.refreshState(); } catch (e) { ctx.behind = /reached/.test(e.message); }
  await quietly();
}

async function start() {
  header = h('header', { class: 'top' });
  main = h('main', {}, h('p', { class: 'loading' }, 'Loading…'));
  try { await startSession(); ctx.state = await get('state'); } catch (e) { return fill(root, h('main', { class: 'narrow' }, h('h1', {}, 'Job Alert didn\'t open'), banner('bad', e.message), h('div', {}, h('button', { onclick: () => location.reload() }, 'Try again')))); }
  fill(root, header, main);
  addEventListener('hashchange', moved);
  addEventListener('focus', back);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) back(); });
  from = location.hash;
  watch();
  await draw(true);
  await bringIn();
  setInterval(() => { if (!document.hidden) back(); }, 120000);      // a page left open shows what checks found meanwhile
}
start();
