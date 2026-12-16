// The search and fit forms (used in Setup and in Settings), and the Settings screen.
import { h, fill, get, post, when, shortDay, plural, toast, oops, button, ask, banner, outside, radios, check, select, download, newId, session } from './lib.js';

// ---- a list of words as chips
export function chips(words, changed, addLabel, suggest) {
  const box = h('div', { class: 'chips' }), listId = suggest && newId();
  let adding = false;
  function draw(focus) {
    const input = h('input', { type: 'text', 'aria-label': addLabel, list: listId, onkeydown: (e) => { if (e.key === 'Enter') { e.preventDefault(); put(); } if (e.key === 'Escape') { adding = false; draw(true); } }, onblur: () => { if (input.value.trim()) put(false); else { adding = false; draw(); } } });
    const put = (more = true) => {
      for (const w of input.value.split(',').map((x) => x.trim()).filter(Boolean)) if (!words.some((x) => x.toLowerCase() === w.toLowerCase())) words.push(w);
      adding = more; changed(words); draw(more);
    };
    const plus = h('button', { type: 'button', class: 'small', 'aria-label': addLabel, onclick: () => { adding = true; draw(true); } }, '+ Add');
    fill(box, words.map((w, i) => h('span', { class: 'chip' }, w, h('button', { type: 'button', 'aria-label': `Remove ${w}`, onclick: () => { words.splice(i, 1); changed(words); draw(true); } }, '×'))),
      adding ? input : plus, listId && h('datalist', { id: listId }, suggest.map((x) => h('option', { value: x }))));
    if (focus) (adding ? input : plus).focus();
  }
  draw();
  return box;
}

// ---- what you're looking for. data.filters is edited in place.
export function searchForm(data, changed = () => {}) {
  const f = data.filters, loc = f.location;
  const bySeniority = (kind) => Object.keys(f.seniority).filter((k) => f.seniority[k] === kind);
  const seniority = (kind) => (words) => {
    for (const k of bySeniority(kind)) if (!words.some((w) => w.toLowerCase() === k)) delete f.seniority[k];
    for (const w of words) f.seniority[w.toLowerCase()] = kind;
    changed();
  };
  const group = (label, help, box) => h('div', { class: 'field' }, h('span', { class: 'label' }, label), help && h('span', { class: 'muted s13' }, help), box);
  const number = (i, label) => { const id = newId(); return [h('label', { for: id, class: 's14' }, label), h('input', { id, class: 'num-in', type: 'number', min: 0, max: 50, value: f.experience_years[i], oninput: (e) => { f.experience_years[i] = e.target.value === '' ? null : Number(e.target.value); changed(); } })]; };
  const cities = chips(loc.cities.map(title), (w) => { loc.cities = w; changed(); }, 'Add a city');
  const states = chips([...loc.states], (w) => { loc.states = w.map((x) => data.states[x.toUpperCase()] ? x.toUpperCase() : Object.keys(data.states).find((k) => data.states[k].toLowerCase() === x.toLowerCase())).filter(Boolean); w.splice(0, w.length, ...loc.states); changed(); }, 'Add a state', Object.entries(data.states).map(([k, v]) => v));
  const narrowed = h('details', loc.states.length || loc.cities.length ? { open: true } : {}, h('summary', { class: 's14' }, 'Narrow to states or cities'),
    h('div', { class: 'stack g12' }, h('p', { class: 'muted s13' }, 'For on-site and hybrid jobs. Leave both empty for anywhere in the United States.'), group('States', '', states), group('Cities', '', cities)));
  return h('div', { class: 'stack g16' },
    h('section', { class: 'card' }, h('h2', {}, 'Job titles'), h('p', { class: 'muted s14' }, 'When a job says how many years of experience it wants, that decides. Words like "lead" or "staff" only decide when it doesn\'t.'),
      group('Show these', 'A job is shown if its title contains one of these.', chips(f.titles, (w) => { f.titles = w; changed(); }, 'Add a title to show')),
      group('Show, but rank lower', 'When the job doesn\'t say how many years.', chips(bySeniority('lower').map(title), seniority('lower'), 'Add a word to rank lower')),
      group('Leave out when no years are stated', '', chips(bySeniority('drop').map(title), seniority('drop'), 'Add a word to leave out when no years are stated')),
      group('Always leave out', '', chips(f.title_exclude, (w) => { f.title_exclude = w; changed(); }, 'Add a word to always leave out'))),
    h('section', { class: 'card' }, h('h2', {}, 'Years of experience'), h('div', { class: 'row' }, number(0, 'From'), number(1, 'To')),
      h('p', { class: 'muted s13' }, 'A job is shown if its range overlaps yours, so "5–10 years" counts. Jobs that don\'t mention years are judged by their title.')),
    h('section', { class: 'card' }, h('h2', {}, 'Location'), h('div', { class: 'field' }, h('span', { class: 'label' }, 'Country you can work in'), h('div', { class: 'chips' }, h('span', { class: 'chip' }, 'United States '))), narrowed,
      h('fieldset', {}, h('legend', { class: 's14' }, 'Ways of working'), [['remote', 'Remote'], ['hybrid', 'Hybrid'], ['onsite', 'On-site']].map(([k, t]) => check(t, loc.arrangements.includes(k), (on) => { loc.arrangements = on ? [...loc.arrangements, k] : loc.arrangements.filter((a) => a !== k); changed(); }))),
      h('fieldset', {}, h('legend', { class: 's14' }, 'Jobs that don\'t say which country'), h('p', { class: 'muted s13' }, 'Some jobs only say "Remote". Many are open to one country only, which may not be yours.'),
        radios('unknown', [['drop', 'Leave them out'], ['keep', 'Show them']], loc.unknown, (v) => { loc.unknown = v; changed(); }))));
}
const title = (w) => w.replace(/\b\w/g, (c) => c.toUpperCase());

// ---- what makes a good fit. data.scoring, data.filters.sponsorship and data.app are edited in place.
export function fitForm(data, changed = () => {}) {
  const s = data.scoring;
  const group = (label, help, words) => h('div', { class: 'field' }, h('span', { class: 'label' }, label), h('span', { class: 'muted s13' }, help), words);
  const id = newId();
  return h('div', { class: 'stack g16' },
    h('section', { class: 'card' }, h('h2', {}, 'Words in the job description'),
      group('Words that make a job a better fit for you', 'Each one found moves a job up the list (3 points, 2 more if it\'s in the title).', chips(s.fit_words, (w) => { s.fit_words = w; changed(); }, 'Add a better-fit word')),
      group('Words almost every job mentions', 'These only nudge the order a little (half a point each).', chips(s.common_words, (w) => { s.common_words = w; changed(); }, 'Add a common word')),
      h('div', { class: 'field' }, h('label', { for: id }, 'Weak matches'), h('span', { class: 'muted s13' }, 'Jobs with fewer points than this go to a separate Low score list and aren\'t listed in emails. 3 points is one better-fit word.'),
        h('input', { id, class: 'num-in', type: 'number', min: 0, max: 100, step: 'any', value: s.low_score_threshold, oninput: (e) => { s.low_score_threshold = e.target.value === '' ? null : Number(e.target.value); changed(); } }))),
    h('section', { class: 'card' }, h('h2', {}, 'Industries, most wanted first'), h('p', { class: 'muted s13' }, 'Jobs at companies higher in this list appear higher. Drag the dotted handle, or use the arrow keys on it.'), industries(data, changed)),
    h('section', { class: 'card' }, h('h2', {}, 'Visa sponsorship'), h('p', { class: 'muted s13' }, 'Your company list comes from public US government records of companies that sponsored H-1B visas.'), sponsorship(data, changed)));
}
export function sponsorship(data, changed) {
  const sp = data.filters.sponsorship;
  return h('div', { class: 'stack g12' },
    h('fieldset', {}, h('legend', { class: 'hidden' }, 'Which companies'), radios('breadth', [[true, 'Companies that sponsored any role', ' (more companies)'], [false, 'Only companies that sponsored design roles', ' (fewer, stronger signal)']], data.app.sponsored_any_role, (v) => { data.app.sponsored_any_role = v; changed('app'); })),
    check('Leave out jobs that say they can\'t sponsor a visa', sp.hide_no_sponsor, (v) => { sp.hide_no_sponsor = v; changed('filters'); }),
    check('Leave out jobs that require US citizenship or a security clearance', sp.hide_citizens_only, (v) => { sp.hide_citizens_only = v; changed('filters'); }),
    h('p', { class: 'muted s13' }, 'If you untick one, those jobs still show, with a tag. They\'re found by the wording of the job, so a few may slip through.'));
}
function industries(data, changed) {
  const s = data.scoring, box = h('div', { class: 'stack g12' });
  let from = null;
  const move = (a, b, focus) => { const [x] = s.industries.splice(a, 1); s.industries.splice(b, 0, x); changed(); draw(); if (focus) box.querySelectorAll('.handle')[b].focus(); };
  function draw() {
    const left = data.industries.filter((i) => !s.industries.includes(i));
    fill(box, h('ol', { class: 'rank' }, s.industries.map((name, i) => {
      const li = h('li', { draggable: 'true', ondragstart: (e) => { from = i; e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', name); li.classList.add('dragging'); }, ondragover: (e) => { e.preventDefault(); li.classList.add('over'); }, ondragleave: () => li.classList.remove('over'),
        ondrop: (e) => { e.preventDefault(); if (from !== null && from !== i) move(from, i); else draw(); from = null; }, ondragend: () => { from = null; draw(); } },
      h('button', { type: 'button', class: 'handle', 'aria-label': `Reorder ${name}: drag, or use the up and down arrow keys`, onkeydown: (e) => { const to = i + (e.key === 'ArrowUp' ? -1 : e.key === 'ArrowDown' ? 1 : 0); if (to !== i) { e.preventDefault(); if (to >= 0 && to < s.industries.length) move(i, to, true); } } }, '⠿'),
      h('span', { class: 'b' }, String(i + 1)), name, h('button', { type: 'button', class: 'x', 'aria-label': `Remove ${name}`, onclick: () => { s.industries.splice(i, 1); changed(); draw(); } }, '×'));
      return li;
    })), left.length > 0 && h('div', { class: 'chips' }, left.map((name) => h('button', { type: 'button', class: 'small', onclick: () => { s.industries.push(name); changed(); draw(); } }, `+ ${name}`))));
  }
  draw();
  return box;
}

export const loadForm = async () => { const d = await get('get_settings'); return { ...d, filters: d.settings.filters, scoring: d.settings.scoring, app: d.settings.app }; };
export const saveSearch = (d) => post('save_settings', { section: 'filters', changes: pick(d.filters, ['titles', 'title_exclude', 'experience_years', 'seniority', 'location']) });
export async function saveFit(d) {
  await post('save_settings', { section: 'app', changes: { sponsored_any_role: d.app.sponsored_any_role } });
  await post('save_settings', { section: 'filters', changes: { sponsorship: d.filters.sponsorship } });
  await post('save_settings', { section: 'scoring', changes: pick(d.scoring, ['fit_words', 'common_words', 'industries', 'low_score_threshold']) });
}
const pick = (o, keys) => Object.fromEntries(keys.map((k) => [k, o[k]]));

// ---- editing one of them from Settings
export async function edit(main, ctx, which) {
  const data = await loadForm(), isSearch = which === 'search', name = isSearch ? 'What you\'re looking for' : 'What makes a good fit';
  ctx.title(name);
  let dirty = false;
  const form = (isSearch ? searchForm : fitForm)(data, () => { dirty = true; ctx.typing = true; });
  ctx.leave(() => { ctx.typing = false; if (dirty) return { title: 'Leave without saving?', yes: 'Leave', no: 'Stay', body: h('p', {}, 'Your changes on this page aren\'t saved yet.') }; });
  const done = async () => { await (isSearch ? saveSearch : saveFit)(data); dirty = false; toast('Saved. Your current jobs are being re-sorted.'); location.hash = '#/settings'; };
  fill(main, h('a', { class: 's14', href: '#/settings' }, '← Settings'), h('h1', { tabindex: -1 }, name), form,
    h('div', { class: 'row' }, button('Save', done, { class: 'primary' }), h('a', { class: 'button', href: '#/settings' }, 'Cancel')));
}

// ---- Settings --------------------------------------------------------------------------------
export const hoursText = (n) => n === 1 ? 'Every hour' : `Every ${n} hours`;
const few = (list, n) => list.length ? list.slice(0, n).join(', ') + (list.length > n ? ` +${list.length - n}` : '') : 'None';
const GITHUB_HAS = ['An email as soon as new jobs that fit you are found', 'A job check each night, even while your computer is off or asleep', 'The same job list, statuses and notes on every computer you use', 'A way to go back to an earlier version of your list', 'Your list stays safe if your computer is lost or replaced'];

// Settings > About: the version, and the update's one next step. After an update that step is Reload: this
// page is still the old one, and says so until it's reloaded (session.changed lives and dies with the page).
export function updateBox(ctx) {
  const s = ctx.state, u = s.update, running = u.state === 'running', old = session.changed && !running;
  const again = async () => { await ctx.refreshState(); document.getElementById('updates')?.replaceWith(updateBox(ctx)); };
  return h('div', { id: 'updates', class: 'stack' },
    h('p', { class: 's14', role: 'status' }, running ? `Updating: ${u.message}…` : old ? `Job Alert was updated to version ${s.version}. Reload this page to finish.`
      : u.available ? `Version ${u.available} is available (you have ${s.version}). Your jobs and settings are kept.` : `Version ${s.version}. This is the newest version we know of.`),
    u.state === 'failed' && !old && banner('bad', u.message),
    old ? h('div', {}, h('button', { type: 'button', class: 'primary', onclick: () => location.reload() }, 'Reload'))
      : running ? null
      : u.available ? h('div', {}, button(u.state === 'failed' ? 'Try again' : 'Update now', async () => { await post('update_now'); await again(); }, { class: 'primary' }))
      : h('div', {}, button('Check for updates', async () => {
        const r = await post('check_updates');
        if (!r.ok) return toast('Couldn\'t reach GitHub. Try again when you\'re online.');
        if (!r.available) return toast(`You have the newest version (${s.version}).`);
        await again();
      })));
}

export async function settings(main, ctx) {
  const data = await loadForm(), s = ctx.state, f = data.filters, sc = data.scoring, github = s.storage === 'github';
  ctx.title('Settings');
  const reload = async () => { await ctx.refreshState(); await settings(main, ctx); };
  const now = async (section, changes, message) => { await post('save_settings', { section, changes }); if (message) toast(message); };
  const card = (id, heading, ...kids) => h('section', { class: 'card', id: `s-${id}`, tabindex: -1 }, kids[0]?.edit ? h('div', { class: 'row between' }, h('h2', {}, heading), h('a', { href: kids[0].edit, 'aria-label': `Edit: ${heading}` }, 'Edit')) : h('h2', {}, heading), kids[0]?.edit ? kids.slice(1) : kids);
  const facts = (...rows) => h('dl', { class: 'facts' }, rows.map(([k, v]) => [h('dt', {}, k), h('dd', {}, v)]));
  const n = (kind) => Object.values(f.seniority).filter((v) => v === kind).length;
  const place = [...f.location.states, ...f.location.cities.map(title)];
  const token = h('p', { class: 's14' }, 'Checking your access token…');
  if (github) get('github_status').then((g) => fill(token, g.unknown ? 'GitHub couldn\'t be reached, so the token wasn\'t checked.' : g.problem === 'expired' ? 'Your access token has expired or was removed. Create a new one and paste it in.' : g.expires ? `Your access token expires on ${shortDay(g.expires)}.` : data.has_token ? 'Your access token has no end date.' : 'No token is saved by Job Alert. Git\'s own sign-in on this computer is used.')).catch(() => fill(token, ''));
  const restore = h('div', { class: 'row' });
  if (github) get('restore_points').then((r) => {
    if (!r.points.length) return fill(restore, h('span', { class: 'muted s14' }, 'No earlier versions yet.'));
    let at = r.points[0];
    fill(restore, h('label', { class: 'label', for: 'restore' }, 'Restore to'), select(r.points.map((p) => [p, when(p)]), at, (v) => { at = v; }, { id: 'restore' }),
      button('Restore', async () => {
        if (!await ask({ title: `Go back to ${when(at)}?`, yes: 'Restore', body: h('p', {}, 'Your jobs, statuses, notes and settings go back to how they were then. You can undo this by restoring again.') })) return;
        await post('restore', { when: at }); toast('Restored.'); await reload();
      }));
  }).catch((e) => fill(restore, h('span', { class: 'muted s14' }, e.message)));
  const file = h('input', { type: 'file', accept: '.json,application/json', class: 'hidden', tabindex: -1, 'aria-hidden': 'true', onchange: async () => {
    const chosen = file.files[0]; file.value = '';
    if (!chosen) return;
    try {
      let d; try { d = JSON.parse(await chosen.text()); } catch (e) { throw new Error('That file isn\'t a Job Alert settings file.'); }
      if (!await ask({ title: 'Replace your settings?', yes: 'Import', body: h('p', {}, `Your search, word lists and industries are replaced by the ones in ${chosen.name}. Your jobs, statuses and notes stay.`) })) return;
      await post('import_settings', { data: d }); toast('Settings imported. Your jobs are being re-sorted.'); await reload();
    } catch (e) { oops(e); }
  } });
  const sections = [['search', 'What you\'re looking for'], ['fit', 'What makes a good fit'], ['companies', 'Companies'], ['checking', 'Checking and pausing'], ['storage', 'Storage and sync'], github && ['notify', 'Notifications'], github && ['github', 'GitHub access'], ['data', 'Your data'], ['about', 'About and updates']].filter(Boolean);
  fill(main, h('div', { class: 'settings' },
    h('nav', { 'aria-label': 'Settings sections' }, sections.map(([id, t]) => h('button', { onclick: () => { const el = document.getElementById(`s-${id}`); el.scrollIntoView({ behavior: 'smooth' }); el.focus({ preventScroll: true }); } }, t))),
    h('div', {}, h('div', { class: 'stack' }, h('h1', { tabindex: -1 }, 'Settings'), h('p', { class: 'muted s14' }, `Everything you chose during setup can be changed here.${github ? ' Settings are saved to your repository, so your other computers get them too.' : ''}`)),
      s.rescore.running && banner('info', s.rescore.total ? `Re-sorting your jobs: ${Math.round(100 * s.rescore.done / s.rescore.total)}% done.` : 'Re-sorting your jobs…'),
      s.rescore.error && !s.rescore.running && banner('', `Your jobs weren't re-sorted: ${s.rescore.error}. The next check does it.`),
      card('search', 'What you\'re looking for', { edit: '#/settings/search' }, facts(['Job titles', `${few(f.titles, 3)} · ${n('lower')} ranked lower · ${n('drop') + f.title_exclude.length} left out`], ['Experience', `${f.experience_years[0]}–${f.experience_years[1]} years`],
        ['Location', `${place.length ? few(place, 4) : 'United States'} · ${f.location.arrangements.map((a) => ({ remote: 'remote', hybrid: 'hybrid', onsite: 'on-site' })[a]).join(', ')} · no country stated: ${f.location.unknown === 'drop' ? 'left out' : 'shown'}`])),
      card('fit', 'What makes a good fit', { edit: '#/settings/fit' }, facts(['Better-fit words', few(sc.fit_words, 5)], ['Common words', few(sc.common_words, 4)], ['Weak matches', `Under ${sc.low_score_threshold} points go to the Low score list`], ['Industries', sc.industries.map((x, i) => `${i + 1} ${x}`).join(' · ') || 'None']),
        h('p', { class: 'muted s13' }, 'Changing words re-sorts the jobs in your current time window straight away.')),
      card('companies', 'Companies', sponsorship(data, (part) => now(part, part === 'app' ? { sponsored_any_role: data.app.sponsored_any_role } : { sponsorship: f.sponsorship }, 'Saved.').catch(oops)), h('p', { class: 's14' }, h('a', { href: '#/companies' }, 'Manage excluded and defunct companies'))),
      card('checking', 'Checking and pausing', h('div', { class: 'row' }, h('label', { class: 'label', for: 'hours' }, 'Check for new jobs'), select(data.hours.map((x) => [x, hoursText(x)]), data.app.fetch_every_hours, (v) => now('app', { fetch_every_hours: v }, 'Saved.').catch(oops), { id: 'hours' })),
        h('h3', {}, s.paused ? 'Job Alert is paused' : 'Job Alert is running'), h('p', { class: 's14' }, `Pausing stops all checks${github ? ' and emails, on this computer and in the cloud' : ''}. Your jobs, notes and settings are kept.`),
        h('div', {}, button(s.paused ? 'Resume' : 'Pause Job Alert', async () => { await post('pause', { paused: !s.paused }); await reload(); }))),
      card('storage', 'Storage and sync', h('p', { class: 's14' }, 'Your job list is kept ', h('span', { class: 'b' }, github ? 'in GitHub' : 'on this computer only'), github ? ` (${s.repo}).` : '.'),
        h('details', {}, h('summary', { class: 's14' }, 'What\'s the difference?'), h('p', { class: 's14' }, 'In GitHub you get:'), h('ul', { class: 'points s14' }, GITHUB_HAS.map((x) => h('li', {}, x))), h('p', { class: 's14' }, 'On this computer only, Job Alert still checks in the background while the computer is on, but there are no emails and the list stays here. When you switch, you choose whether to bring your jobs along or start over.')),
        h('p', { class: 's14' }, github ? h('a', { href: '#/switch-local' }, 'Switch to this computer only') : h('a', { href: '#/switch-github' }, 'Switch to GitHub')),
        github && h('h3', {}, 'Restore an earlier version'), github && h('p', { class: 's14' }, 'Puts your jobs, statuses, notes and settings back the way they were at a chosen time. The restore can itself be undone.'), github && restore),
      github && card('notify', 'Notifications', h('p', { class: 's14' }, 'One email after each check that finds new jobs, from notifications@github.com to the email on your GitHub account. No email when there\'s nothing new.'),
        h('div', { class: 'row' }, h('label', { class: 'label', for: 'emaildays' }, 'Email me about jobs posted in the last'),
          select(data.email_days.map((x) => [x, x === 0 ? 'Any time' : x === 1 ? '1 day' : `${x} days`]), data.app.email_posted_days, (v) => now('app', { email_posted_days: v }, 'Saved.').catch(oops), { id: 'emaildays' })),
        h('p', { class: 'muted s13' }, 'Jobs posted earlier are still in your list; they just aren\'t emailed. Jobs whose site gives no posted date are always emailed.'),
        h('div', {}, button('Send a test email', async () => { await post('send_test'); toast('Sent. Look for "Job Alert: test notification". It can take a few minutes.'); }))),
      github && card('github', 'GitHub access', token, h('p', { class: 's14' }, h('a', { href: '#/replace-token' }, 'Replace token')), h('p', { class: 'muted s13' }, 'Checked when you open Job Alert. You\'re reminded from 3 weeks before it expires.'), h('p', { class: 's14' }, h('a', { href: '#/activity' }, 'See this month\'s GitHub cloud minutes'))),
      card('data', 'Your data', h('div', { class: 'row' }, button('Export jobs to CSV', async () => download('job-alert-jobs.csv', `﻿${await get('export_csv')}`, 'text/csv')),
        button('Export settings', async () => download('job-alert-settings.json', JSON.stringify(await get('export_settings'), null, 1), 'application/json')), h('button', { onclick: () => file.click() }, 'Import settings'), file),
        h('p', { class: 'muted s13' }, 'The CSV opens in any spreadsheet app and includes each job\'s status, dates and notes. Exported settings never include your access token or notes, so they\'re safe to share with a friend as a starting point.')),
      card('about', 'About Job Alert', updateBox(ctx),
        h('h3', {}, 'Uninstall'), h('p', { class: 's14' }, `Removes Job Alert from this computer: its schedule, launcher${github ? ' and saved token. Your repository and everything in it stays on GitHub. Job Alert is also paused, so the cloud check stops checking and emailing.' : '. Your jobs stay in a folder on this computer.'}`),
        h('div', {}, button('Uninstall from this computer', async () => {
          if (!await ask({ title: 'Uninstall Job Alert from this computer?', yes: 'Uninstall', danger: true, body: h('p', {}, 'Checks stop, and this page stops working. Your jobs, statuses and notes are kept.') })) return;
          await post('uninstall');
          fill(document.getElementById('app'), h('main', { class: 'narrow' }, h('h1', {}, 'Job Alert is being removed'), h('p', {}, 'You can close this page.')));
          ctx.stop();
        }, { class: 'danger' }))))));
}
