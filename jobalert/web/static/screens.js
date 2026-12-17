// The everyday screens: Jobs, a job's details, Companies, Check yourself, Activity.
import { h, fill, get, post, when, dayOnly, shortDay, fullDay, plural, toast, oops, button, ask, banner, bar, outside, tabs, select, copy, newId, sortHead, sortRows, info } from './lib.js';

// ---- Check now: the button, and what became of it
export function checkNow(ctx) {
  const s = ctx.state, running = s.check.running;
  return button(running ? 'Checking…' : 'Check now', async () => {
    await post('check_now'); toast('Starting a check. It can take up to a minute to begin.'); await ctx.refresh();
  }, { disabled: running || s.paused });
}
export function checkEnded(before, s) {
  const c = s.check;
  if (c.stopped && before.waiting) return 'The check didn\'t start. Try again, or restart your computer.';
  if (c.stopped) return 'The check stopped before it finished. The next one starts by itself.';
  if (!c.asked) return '';
  if (c.reason) return /reach/.test(c.reason) ? 'GitHub couldn\'t be reached, so no check ran. Are you online?' : c.reason === 'paused' ? 'Job Alert is paused.' : 'Another computer started a check, so this one didn\'t. Its new jobs will show here when it\'s done.';
  if (s.try?.status === 'offline') return 'This computer is offline, so no check ran.';
  if (s.try && s.try.status !== 'ok') return 'The internet connection kept failing, so the check didn\'t finish.';
  return s.last ? `Check finished: ${plural(s.last.new, 'new job')}.` : '';
}

// ---- Jobs ------------------------------------------------------------------------------------
const view = { status: 'New', search: '', tab: 'm', show: 100, sort: { by: '', dir: 'asc' } };
const FIT = { 'Strong fit': 'strong', 'Good fit': 'good' };
export const fit = (label) => h('span', { class: `fit ${FIT[label] || ''}` }, label || '—');
const tagText = (t) => t.reposted ? `Reposted on ${fullDay(t.reposted)}` : t.closed ? `Closed on ${fullDay(t.closed)}`
  : t.text.replace(/\b\d{4}-\d\d-\d\d\b/g, fullDay);      // dates are saved as 2026-12-16
// under the title of a job found well after its posted date
const late = (j) => j.found_late ? { text: `Posted ${j.posted_over_month ? 'over a month ago' : fullDay(j.posted_day)}, but found ${dayOnly(j.found_day) === 'Today' ? 'today' : `on ${fullDay(j.found_day)}`}` } : null;
const tagsOf = (j, list = j.tags) => tags([late(j), ...list].filter(Boolean));
// ---- Posted and Found dates (FR3)
export const postedText = (j) => j.posted_day ? (j.posted_over_month ? 'Over a month ago' : shortDay(j.posted_day)) : 'Not shown';
const REASONS = [
  ['Taken down and put back', 'the company removed the posting and later listed it again.'],
  ['Edited', 'the company changed the title or details, so it matched your search only after the edit.', 'title'],
  ['Not public at first', 'some jobs are dated days before they\'re shown to everyone, or are opened to employees or agencies first.'],
  ['Just started reading this company', 'Job Alert began checking its site that day.', 'new_company'],
  ['Your search changed', 'you added a title, place or other setting that let this job in.', 'search'],
  ['The site couldn\'t be read for a while', 'it was down or blocking checks.'],
  ['Too far down the results', 'on a very busy site the job was past the pages Job Alert reads.']];
function foundInfo(j, emails) {
  const found = fullDay(j.found), posted = j.posted_day ? (j.posted_over_month ? 'over a month ago' : `on ${fullDay(j.posted_day)}`) : '';
  const known = { new_company: `Job Alert started checking ${j.company}'s site on ${found}, so jobs already posted there show up as found that day.`,
    title: (x) => `The company changed the title. It matched under the new one on ${fullDay(x.at)}.`,
    search: (x) => `It matched after you changed your search on ${fullDay(x.at)}.` };
  let more = false;
  return info(`About the Found date: ${found}`, (close, redraw) => {
    const out = [h('p', {}, j.found === j.first_seen ? `Found ${found} is when Job Alert first saw this job on ${j.company}'s site. `
      : `Found ${found} is when this job first matched your search. Job Alert first saw it on ${j.company}'s site on ${fullDay(j.first_seen)}. `,
      posted ? `${j.company} says it was posted ${posted}.` : `${j.company}'s site doesn't say when it was posted.`)];
    if (!more) return [...out, h('p', {}, h('button', { type: 'button', class: 'more', onclick: () => { more = true; redraw(); } }, 'More…'))];
    const kinds = new Set(j.found_why.map((x) => x.kind));
    if (kinds.size) out.push(h('p', { class: 'b' }, 'What Job Alert knows'), h('ul', {}, j.found_why.map((x) => h('li', {}, typeof known[x.kind] === 'function' ? known[x.kind](x) : known[x.kind]))));
    out.push(h('p', { class: 'b' }, kinds.size ? 'Other reasons the dates can differ' : 'Why the dates can differ'),
      h('ul', {}, REASONS.filter((r) => !kinds.has(r[2])).map(([t, d]) => h('li', {}, h('span', { class: 'b' }, `${t}: `), d))),
      emails && h('p', { class: 'muted s13' }, 'Seeing too many old jobs in your emails? Change how far back they go in ', h('a', { href: '#/settings', onclick: close }, 'Settings → Notifications'), '.'));
    return out;
  });
}
const foundCell = (j, emails) => h('span', { class: 'nowrap' }, shortDay(j.found), foundInfo(j, emails));

const tags = (list) => list.length ? h('div', { class: 'row' }, list.map((t) => h('span', { class: 'tag' }, tagText(t)))) : null;

// when a check finished (older entries only know when it started); a check paused by sleep
// (laptop closed at 4 PM, opened at 8 PM) finishes, and emails, long after it started
const done = (r) => r.finished || r.at;
const place = (r) => r.to ? 'Computer' : r.only?.length ? `Re-check · ${r.only.join(', ')}` : r.where === 'cloud' ? 'GitHub cloud' : 'Computer';
const LONG_MS = 15 * 60 * 1000;
function lastCheck(s) {
  if (s.check.running && s.check.waiting) return 'A check starts within a minute.';
  if (s.check.running) return s.check.total ? `Checking now: ${s.check.done} of ${s.check.total} companies.` : 'Checking now…';
  if (!s.last && !s.cloud) return 'No check has run yet.';
  const l = s.last;
  const next = s.paused ? ' Paused: no checks until you resume.' : l ? ` Next ${nextCheck(s)}.` : '';
  return l ? `Last check ${when(done(l))} on this computer: ${plural(l.new, 'new job')}.${next}` : `Last check ${when(done(s.cloud))} in GitHub's cloud: ${plural(s.cloud.new, 'new job')}.${next}`;
}
export function nextCheck(s) {
  const at = new Date(new Date(s.last_laptop || s.last?.at || 0).getTime() + s.hours * 36e5);
  return at <= new Date() ? 'when this computer is next awake and online, within the hour' : `around ${when(at.toISOString()).replace('Today ', '')}`;
}

export async function jobs(main, ctx) {
  const data = await get('jobs');
  ctx.title('Jobs');
  let win = data.window;
  const body = h('div', { class: 'stack g16' });
  const controls = h('div', { class: 'row g16' });
  const matching = () => {
    const since = win ? new Date(new Date(`${data.today}T12:00:00`).getTime() - win * 864e5).toISOString().slice(0, 10) : '';
    const q = view.search.trim().toLowerCase();
    return data.jobs.filter((j) => (view.status === 'All' || j.status === view.status)
      && (view.status !== 'New' && view.status !== 'All' || !since || !j.age || j.age >= since)
      && (!q || j.title.toLowerCase().includes(q) || j.company.toLowerCase().includes(q)));
  };
  function drawControls() {
    const timed = view.status === 'New' || view.status === 'All';
    const search = h('input', { id: 'q', type: 'search', value: view.search, placeholder: 'Title or company', oninput: (e) => { view.search = e.target.value; view.show = 100; draw(); } });
    fill(controls,
      h('div', { class: 'row' }, h('span', { class: 'label' }, 'New in the last'),
        timed ? h('div', { class: 'segments', role: 'group', 'aria-label': 'New in the last: posted or found' , title: 'Posted or found in this time' }, data.windows.map((d) =>
          h('button', { type: 'button', 'aria-pressed': String(d === win), onclick: () => { win = d; post('set_window', { days: d }).catch(oops); drawControls(); draw(); } }, d === 0 ? 'Any time' : d === 1 ? '1 day' : `${d} days`)))
          : h('span', { class: 'muted s14' }, `any time (all your ${view.status} jobs are listed)`)),
      h('div', { class: 'row' }, h('label', { class: 'label', for: 'status' }, 'Status'),
        select([...data.statuses, 'All'].map((x) => [x, x]), view.status, (x) => { view.status = x; view.show = 100; drawControls(); draw(); }, { id: 'status' })),
      h('div', { class: 'row grow' }, h('label', { class: 'label', for: 'q' }, 'Search'), h('div', { class: 'grow' }, search)));
  }
  async function change(job, to) {
    const from = job.status;
    job.status = to;
    try { await post('set_status', { key: job.key, status: to }); } catch (e) { job.status = from; oops(e); }
    draw();
    if (job.status === to && from !== to) toast(`${to}: ${job.title}`, 'Undo', () => change(job, from));
  }
  function draw() {
    const all = matching(), main_ = all.filter((j) => !j.low), low = all.filter((j) => j.low);
    const cols = [
      { label: 'Fit', key: (j) => j.score, first: 'desc', descText: 'best first', ascText: 'lowest first' },
      { label: 'Job', key: (j) => j.title },
      { label: 'Company', key: (j) => j.company },
      { label: 'Location', key: (j) => j.locations.filter(Boolean)[0] || '' },
      { label: 'Posted', key: (j) => j.posted_day, first: 'desc', descText: 'newest first', ascText: 'oldest first' },
      { label: 'Found', key: (j) => j.found, first: 'desc', descText: 'newest first', ascText: 'oldest first' },
      { label: 'Status', key: (j) => data.statuses.indexOf(j.status), ascText: 'in list order', descText: 'in reverse order' }];
    const list = sortRows(view.tab === 'l' ? low : main_, cols, view.sort);
    fill(body,
      tabs('Job lists', [['m', `Matches (${main_.length})`], ['l', `Low score (${low.length})`]], view.tab, (t) => { view.tab = t; view.show = 100; draw(); }),
      view.tab === 'l' && h('p', { class: 'muted s14' }, 'These match your titles and location, but have few of your better-fit words. They aren\'t listed in your emails.'),
      h('div', { class: 'scroll' }, list.length ? h('table', {},
        sortHead(cols, view.sort, draw),
        h('tbody', {}, list.slice(0, view.show).map((j) => h('tr', {},
          h('td', {}, fit(j.label)),
          h('td', { class: 'jobcell' }, h('div', { class: 'stack g4' }, h('a', { class: 'jobtitle', href: `#/job/${encodeURIComponent(j.key)}` }, j.title),
            h('span', { class: 'muted s13' }, j.reason), tagsOf(j))),
          h('td', { class: 'company' }, h('div', { class: 'stack g4' }, h('span', {}, j.company), j.industries.length > 0 && h('span', { class: 'muted s13' }, j.industries.slice(0, 2).join(' · ')))),
          h('td', { class: 'place' }, j.locations.slice(0, 2).join('; ') + (j.locations.length > 2 ? ` and ${j.locations.length - 2} more` : '') || 'Not stated'),
          h('td', { class: `nowrap${j.posted_day ? '' : ' muted'}` }, postedText(j)),
          h('td', { class: 'nowrap' }, foundCell(j, data.emails)),
          h('td', {}, select(data.statuses.map((x) => [x, x]), j.status, (x) => change(j, x), { 'aria-label': `Status for ${j.title}` }))))))
        : h('div', { class: 'empty' }, data.jobs.length ? 'No jobs here. Try a longer time, another status, or clear the search.' : 'No jobs yet. They appear here after the first check.')),
      list.length > view.show && h('button', { onclick: () => { view.show += 200; draw(); } }, `Show more (${list.length - view.show} left)`));
  }
  fill(main, ctx.banners(), h('div', { class: 'row between' }, h('h1', { tabindex: -1 }, 'Jobs'), h('span', { class: 'muted s14' }, lastCheck(ctx.state), ' ', h('a', { href: '#/activity' }, 'Activity'), ' ', checkNow(ctx))),
    controls, body, h('p', { class: 'muted s13' }, 'Jobs you\'ve marked Saved, Applied or later stay under their status, even after the posting closes.', data.emails && ' Jobs named in an email stay here for 30 days.'));
  drawControls();
  draw();
}

// ---- a job -----------------------------------------------------------------------------------
function marked(text, words) {
  const escaped = words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/[\s-]+/g, '[\\s-]+')).sort((a, b) => b.length - a.length);
  const years = '\\d{1,2}\\s*\\+?(?:\\s*(?:-|–|to)\\s*\\d{1,2}\\s*\\+?)?\\s*(?:years?|yrs?)\\b';
  const re = new RegExp(`(${years})${escaped.length ? `|(?<![A-Za-z0-9])(?:${escaped.join('|')})(?![A-Za-z0-9])` : ''}`, 'gi');
  const out = [];
  let at = 0;
  for (const m of text.matchAll(re)) {
    out.push(text.slice(at, m.index), h('mark', { class: m[1] ? 'years' : '' }, m[0]));
    at = m.index + m[0].length;
  }
  return [...out, text.slice(at)];
}
export async function job(main, ctx, key) {
  const j = await get('job', { key });
  ctx.title(j.title);
  const status = h('div', { class: 'stack g12' }), saved = h('span', { class: 'muted s13', role: 'status' }, 'Saved as you type.');
  async function pick(s) {
    try { await post('set_status', { key, status: s }); Object.assign(j, await get('job', { key })); drawStatus(); } catch (e) { oops(e); }
  }
  function drawStatus() {
    fill(status,
      h('div', { class: 'pills', role: 'radiogroup', 'aria-label': 'Status' }, j.statuses.map((s) => h('button', { type: 'button', role: 'radio', 'aria-checked': String(s === j.status), onclick: () => pick(s) }, s))),
      h('span', { class: 'muted s13' }, 'Any status can be changed back. Saved instantly.'),
      h('h3', {}, 'History'),
      h('ol', { class: 'plain s14' }, [...j.history].reverse().map((x) => h('li', {}, `${x.status}: ${when(x.at)}`)), h('li', {}, `New: ${when(j.first_seen)}`)));
  }
  let timer, note = j.note;
  const save = async () => {
    clearTimeout(timer);
    if (area.value === note) return;
    const text = area.value;
    try { saved.textContent = 'Saving…'; await post('set_note', { key, text }); note = text; saved.textContent = 'Saved.'; } catch (e) { saved.textContent = `Not saved: ${e.message}`; }
  };
  const area = h('textarea', { id: 'notes', rows: 4, value: j.note, placeholder: 'Recruiter name, interview date, anything to remember',
    oninput: () => { clearTimeout(timer); saved.textContent = 'Typing…'; timer = setTimeout(save, 700); }, onblur: save });
  ctx.leave(save);
  drawStatus();
  fill(main, h('a', { class: 's14', href: '#/jobs' }, '← All jobs'),
    h('div', { class: 'stack' }, h('h1', { tabindex: -1 }, j.title),
      h('span', {}, [j.company, ...j.industries, (j.addresses || j.locations).join('; ')].filter(Boolean).join(' · ')),
      h('span', { class: 'muted s14' }, `Posted ${postedText(j)} · Found `, foundCell(j, j.emails), ` · ${j.closed ? `Posting closed ${shortDay(j.closed)}` : 'Posting open'}`),
      tagsOf(j, j.tags.filter((t) => !t.closed)),
      /^https?:\/\//.test(j.url || '') && h('div', { class: 'row' }, outside(j.url, ['Open job posting', h('span', { 'aria-hidden': 'true' }, ' ↗')], { class: 'button primary big' }),
        h('span', { class: 'muted s13' }, j.closed ? `On ${j.company}'s site. It may have been taken down.` : `On ${j.company}'s site, where you apply.`))),
    h('div', { class: 'cols' },
      h('section', { class: 'card main' }, h('div', { class: 'row between' }, h('h2', {}, 'Job description'), h('span', { class: 'muted s13' }, 'Saved when first seen. It stays here if the posting is taken down.')),
        j.description ? h('div', { class: 'description' }, marked(j.description, j.words)) : h('p', { class: 'muted' }, 'No description is saved for this job. Open the posting to read it.')),
      h('aside', {},
        h('section', { class: 'card' }, h('h2', {}, 'Status'), status),
        h('section', { class: 'card' }, h('label', { for: 'notes' }, h('h2', {}, 'Notes')), area, saved),
        h('section', { class: 'card s14' }, h('h2', {}, `Why it matched · score ${Math.round(j.score * 10) / 10}`), h('div', {}, fit(j.label)),
          h('ul', { class: 'points' }, j.why.map((w) => h('li', {}, w.charAt(0).toUpperCase() + w.slice(1))))))));
}

// ---- Companies -------------------------------------------------------------------------------
const BOARDS = { workday: 'Workday', greenhouse: 'Greenhouse', lever: 'Lever', ashby: 'Ashby', icims: 'iCIMS', smartrecruiters: 'SmartRecruiters', eightfold: 'Eightfold', avature: 'Avature', workable: 'Workable', jobvite: 'Jobvite', ukg: 'UKG' };
export const boardName = (b) => !b ? 'Can\'t be read yet' : BOARDS[b] || (b.includes('custom') ? 'Own site' : b.charAt(0).toUpperCase() + b.slice(1));
const HELP = { active: 'Checked on every run. H-1B visas: how many the company filed for in the last 3 years, for any role.', attention: 'Couldn\'t be checked for 3 days in a row. Listed in every email until fixed.',
  excluded: 'You removed these. They aren\'t checked until you add them back.',
  defunct: 'Couldn\'t be fixed. They\'re still tried without telling you. If one starts working, it moves back to Active.' };
const cv = { tab: 'active', search: '', show: 60, same: false, sort: { by: 'H-1B visas', dir: 'desc' } };   // biggest sponsors first, as the list comes

export async function companies(main, ctx) {
  const data = await get('companies');
  ctx.title('Companies');
  const list = h('div', { class: 'stack g16' });
  const reload = () => companies(main, ctx);
  const act = async (args, message, undo) => {
    await post('company_action', args);
    if (message) toast(message, undo && 'Undo', undo && (async () => { try { await post('company_action', undo); await reload(); } catch (e) { oops(e); } }));
    await reload();
  };
  const decide = async (i, ...action) => {        // a pair under "Possibly the same company": the list stays open, on the next pair
    await act(...action);
    const left = main.querySelectorAll('details.same .between');
    (left[Math.min(i, left.length - 1)] || main).querySelector('button')?.focus({ preventScroll: true });
  };
  async function editTags(c) {
    let picked = new Set(c.industries);
    const ok = await ask({ title: `Industries for ${c.name}`, yes: 'Save', body: h('div', { class: 'stack' }, data.industries.map((i) => {
      const box = h('input', { type: 'checkbox', checked: picked.has(i), onchange: (e) => e.target.checked ? picked.add(i) : picked.delete(i) });
      return h('label', { class: 'opt' }, box, i);
    })) });
    if (!ok) return;
    await act({ action: 'tags', name: c.name, industries: [...picked] }, 'Saved. Scores are being updated.');
    [...main.querySelectorAll('button.edit')].find((b) => b.dataset.name === c.name)?.focus({ preventScroll: true });
  }
  // the industry itself is the button to change it (not for companies that were set aside)
  const industry = (c, where) => ['excluded', 'defunct'].includes(where) ? c.industries.join(', ')
    : button(c.industries.join(', ') || 'Add industry', () => editTags(c), { class: 'edit', title: 'Change industry', 'data-name': c.name, 'aria-label': `Change industry for ${c.name}: ${c.industries.join(', ') || 'none yet'}` });
  function actions(c, where) {
    const b = (text, run, label) => button(text, run, { class: 'small', 'aria-label': `${label || text}: ${c.name}` });
    if (where === 'excluded') return [b('Add back', () => act({ action: 'include', name: c.name }, `${c.name} is checked again.`))];
    if (where === 'defunct') return [b('Add back', () => act({ action: 'include', name: c.name }, `${c.name} is checked again.`))];
    const out = [];
    if (c.board) out.push(b('Re-check', async () => {
      const r = await post('recheck', { name: c.name });
      toast(!r.started ? 'A re-check is already running.' : ctx.state.check.running ? `A check is running. ${c.name.replace(/\.$/, '')} will be re-checked right after it.` : `Re-checking ${c.name.replace(/\.$/, '')}.`);
      ctx.refresh();
    }));
    if (c.merged) out.push(b('Undo merge', () => act({ action: 'unmerge', name: c.merged, other: c.name }, 'They\'re separate again.')));
    if (where === 'attention') out.push(b('Move to defunct', () => act({ action: 'defunct', name: c.name }, `${c.name} was moved to Defunct.`, { action: 'include', name: c.name })));
    else if (c.added) out.push(b('Remove', () => act({ action: 'remove', name: c.name }, `${c.name} was removed.`)));
    else out.push(b('Exclude', () => act({ action: 'exclude', name: c.name }, `${c.name} won't be checked.`, { action: 'include', name: c.name })));
    return out;
  }
  function draw() {
    const q = cv.search.trim().toLowerCase();
    const found = (w) => data.lists[w].filter((c) => !q || c.name.toLowerCase().includes(q) || c.industries.join(' ').toLowerCase().includes(q));
    const cols = [{ label: 'Company', key: (c) => c.name }, { label: 'H-1B visas', key: (c) => c.h1b, first: 'desc', descText: 'most first', ascText: 'fewest first' },
      { label: 'Industry', key: (c) => c.industries.join(', ') },
      { label: 'Job board', key: (c) => boardName(c.board) }, { label: 'Last new job', key: (c) => c.last_new, first: 'desc', descText: 'newest first', ascText: 'oldest first' },
      { label: 'Notes', key: (c) => c.note }, { label: 'Actions', hidden: true }];
    const rows = sortRows(found(cv.tab), cols, cv.sort);
    fill(list,
      tabs('Company lists', [['active', 'Active'], ['attention', 'Needs attention'], ['excluded', 'Excluded'], ['defunct', 'Defunct']].map(([id, t]) => [id, `${t} (${data.lists[id].length})`]), cv.tab, (t) => { cv.tab = t; cv.show = 60; draw(); }),
      h('p', { class: 'muted s14' }, HELP[cv.tab]),
      h('div', { class: 'scroll' }, rows.length ? h('table', { class: 'firms' },
        sortHead(cols, cv.sort, draw),
        h('tbody', {}, rows.slice(0, cv.show).map((c) => h('tr', {}, h('td', { class: 'firm' }, h('span', { class: 'b' }, outside(c.url, c.name))), h('td', { class: 'nowrap h1b', 'data-l': 'H-1B visas' }, c.h1b === '' ? '—' : c.h1b.toLocaleString('en-US')), h('td', {}, industry(c, cv.tab)), h('td', {}, boardName(c.board)),
          h('td', { class: 'nowrap', 'data-l': 'Last new job' }, dayOnly(c.last_new)), h('td', { class: 'note' }, c.note), h('td', { class: 'acts' }, h('div', { class: 'row' }, actions(c, cv.tab)))))))
        : h('div', { class: 'empty' }, q ? 'No company matches that search.' : 'None.')),
      rows.length > cv.show && h('button', { onclick: () => { cv.show += 200; draw(); } }, `Show more (${rows.length - cv.show} left)`));
  }
  const q = ctx.state.quiet, one = q.names?.length > 0, running = q.running && !one;   // a Re-check of one company only toasts
  const quietCard = h('section', { class: 'card' }, h('h2', {}, 'Check quiet companies now'),
    h('p', { class: 's14' }, 'Re-reads every company with no new job in 14 days, in case it moved its job board. This already runs every week. Use it if jobs here don\'t match what you see on a company\'s own careers page.'),
    running ? [h('p', { class: 's14', role: 'status' }, q.waiting ? 'Waiting for a running check to finish…' : q.total ? `Checking: ${q.done} of ${q.total} done` : 'Starting…'), bar(q.total ? q.done / q.total : 0, 'Check progress')]
      : h('div', { class: 'row' }, button(data.quiet_due ? `Check ${plural(data.quiet_due, 'quiet company', 'quiet companies')}` : 'No quiet companies now', async () => {
        await post('recheck', {}); await ctx.refreshState(); await reload();
      }, { disabled: !data.quiet_due })),
    !running && !one && q.checked !== undefined && h('p', { class: 'muted s13' }, quietResult(q)),
    !running && !one && (q.error || q.stopped) && h('p', { class: 'muted s13' }, `The last re-check didn't finish${q.error ? `: ${q.error}` : ''}.`));
  const input = h('input', { id: 'addco', type: 'text', placeholder: 'e.g. careers.example.com' });
  const result = h('p', { class: 's14', role: 'status' });
  const form = h('form', { class: 'row', onsubmit: async (e) => {
    e.preventDefault();
    if (go.disabled) return;
    go.disabled = true; result.textContent = 'Looking for its job board…';
    try { const r = await post('company_action', { action: 'add', text: input.value }); result.textContent = r.message; if (r.status === 'added' || r.status === 'needs_reader') { toast(r.message); await reload(); } } catch (x) { result.textContent = x.message; }
    go.disabled = false;
  } }, h('div', { class: 'grow' }, input));
  const go = h('button', { class: 'primary' }, 'Add');
  form.append(go);
  fill(main, h('h1', { tabindex: -1 }, 'Companies'),
    h('p', { class: 'muted s14' }, `${plural(data.checked, 'job board')} checked, from US government H-1B records. Companies whose site can't be read automatically are on `, h('a', { href: '#/yourself' }, 'Check yourself'), '.'),
    h('div', { class: 'cards' }, quietCard,
      h('section', { class: 'card' }, h('h2', {}, 'Add a company'), h('p', { class: 's14' }, 'For a company that isn\'t in the government records. Job Alert finds its job board for you.'),
        h('label', { class: 'label', for: 'addco' }, 'Company name or careers page address'), form, result)),
    data.need_reader.length > 0 && h('section', { class: 'card' }, h('h2', {}, data.need_reader.length === 1 ? '1 company needs its own reader' : `${data.need_reader.length} companies need their own reader`),
      h('p', { class: 's14' }, `${data.need_reader.join(', ')}: Job Alert can't read the jobs page yet. Copy this prompt into Claude. It explains how to build the reader. Until then, the company is on your Check yourself page.`),
      h('div', { class: 'row' }, button('Copy prompt for Claude', async (b) => { await copy((await get('reader_prompt')).prompt); b.textContent = 'Copied. Paste it into Claude'; }),
        data.need_reader.map((n) => button(`Remove ${n}`, () => act({ action: 'remove', name: n }, `${n} was removed.`))))),
    data.suggestions.length > 0 && h('details', { class: 'card same', open: cv.same, ontoggle: (e) => { cv.same = e.target.open; } }, h('summary', { class: 'b' }, `Possibly the same company (${data.suggestions.length})`),
      h('div', { class: 'stack g12' }, data.suggestions.map((s, i) => h('div', { class: 'row between' }, h('span', { class: 's14' }, `"${s.keep}" and "${s.other}" both use ${s.website}.`),
        h('span', { class: 'row' }, button('Merge', () => decide(i, { action: 'merge', name: s.keep, other: s.other }, 'Merged.', { action: 'unmerge', name: s.keep, other: s.other }), { class: 'small' }),
          button('Keep separate', () => decide(i, { action: 'separate', name: s.keep, other: s.other }), { class: 'small' })))),
        h('p', { class: 'muted s13' }, 'Merged companies show under one name. A merge can be undone.'))),
    h('div', { class: 'row' }, h('label', { class: 'label', for: 'cq' }, 'Search'), h('input', { id: 'cq', type: 'search', value: cv.search, placeholder: 'Company or industry', oninput: (e) => { cv.search = e.target.value; cv.show = 60; draw(); } })),
    list);
  draw();
}
export function quietResult(q) {
  if (q.error || q.stopped) return `The re-check of ${(q.names || []).join(', ') || 'quiet companies'} didn't finish${q.error ? `: ${q.error}` : ''}.`;
  if (q.names?.length === 1) {
    const n = q.names[0];
    const board = q.moved?.[n] ? `${n} moved to a new job board. Job Alert now reads that one.` : q.needs_reader?.includes(n) ? `${n}: no readable job board found on its careers page.`
      : q.skipped?.includes(n) ? `${n} asked Job Alert to slow down, so it's tried again later.` : '';
    const jobs = q.status === undefined ? '' : q.status !== 'ok' ? 'Its jobs weren\'t read: no internet connection, or checks are paused.'
      : q.refused?.includes(n) ? `${n} wasn't read: ${siteOf(q.board)} says this computer sends too many requests. It's tried again at the next check.`
      : q.failed?.[n] ? `${n} couldn't be read: ${whyText(q.failed_why?.[n])}. It's tried again at the next check.`
      : `${n} was re-checked: ${q.new ? plural(q.new, 'new match', 'new matches') : 'no new matches'}${q.emailed ? ', emailed' : ''}.`;
    const unread = q.refused?.includes(n) || q.failed?.[n];       // then nothing can be said about its board
    return [(!unread || q.moved?.[n]) && board, jobs].filter(Boolean).join(' ') || `${n} was re-checked. Nothing has changed.`;
  }
  return `Last re-check (${when(q.at)}): ${plural(q.checked, 'company', 'companies')}, ${Object.keys(q.moved || {}).length} moved to a new board, ${q.needs_reader?.length || 0} with no readable board.`;
}

// ---- Check yourself --------------------------------------------------------------------------
const yv = { show: 'due', search: '', sort: { by: '', dir: 'asc' } };
export async function yourself(main, ctx) {
  const data = await get('check_yourself');
  ctx.title('Check yourself');
  const list = h('div', { class: 'stack g16' });
  async function mark(c, done) {
    await post('company_action', { action: done ? 'checked' : 'unchecked', name: c.name });
    Object.assign(c, done ? { checked: new Date().toLocaleDateString('en-CA'), due: false } : { checked: '', due: true });
    draw(); ctx.refreshState();
    if (done) toast(`${c.name} is checked.`, 'Undo', () => mark(c, false).catch(oops));
  }
  function draw() {
    const q = yv.search.trim().toLowerCase();
    const match = data.companies.filter((c) => !q || c.name.toLowerCase().includes(q));
    const cols = [{ label: 'Company', key: (c) => c.name }, { label: 'Why Job Alert can\'t', key: (c) => c.reason },
      { label: 'Design jobs sponsored (3 years)', key: (c) => c.design || 0, first: 'desc', descText: 'most first', ascText: 'fewest first' },
      { label: 'Last checked', key: (c) => c.checked, first: 'desc', descText: 'newest first', ascText: 'oldest first' }, { label: 'Actions', hidden: true }];
    const due = match.filter((c) => c.due), rows = sortRows(yv.show === 'due' ? due : match, cols, yv.sort);
    fill(list, tabs('Lists', [['due', `Due (${due.length})`], ['all', `All (${match.length})`]], yv.show, (t) => { yv.show = t; draw(); }),
      h('div', { class: 'scroll' }, rows.length ? h('table', {}, sortHead(cols, yv.sort, draw),
        h('tbody', {}, rows.map((c) => h('tr', {}, h('td', {}, h('div', { class: 'stack g4' }, h('span', { class: 'b' }, outside(c.link, c.name)), c.label && h('span', { class: 'muted s13' }, c.label), h('span', { class: 'muted s13' }, c.industries.join(', ')))),
          h('td', {}, c.reason), h('td', {}, c.design ? String(c.design) : '—'), h('td', { class: 'nowrap' }, c.checked ? dayOnly(c.checked) : 'Never', c.due ? '' : ' ✓'),
          h('td', {}, h('div', { class: 'row' }, button('Checked today', () => mark(c, true), { class: 'small', 'aria-label': `Checked today: ${c.name}` }),
            button('Exclude', async () => { await post('company_action', { action: 'exclude', name: c.name }); data.companies = data.companies.filter((x) => x !== c); draw(); toast(`${c.name} won't be listed.`, 'Undo', async () => { try { await post('company_action', { action: 'include', name: c.name }); await yourself(main, ctx); } catch (e) { oops(e); } }); }, { class: 'small', 'aria-label': `Exclude: ${c.name}` })))))))
        : h('div', { class: 'empty' }, yv.show === 'due' ? 'All done for now.' : 'No companies.')));
  }
  fill(main, h('h1', { tabindex: -1 }, 'Check yourself'),
    h('p', { class: 's14' }, `Job Alert can't read these companies' job pages. Open each one yourself and press "Checked today". It comes back after ${plural(data.due_days, 'day')}.`),
    data.industries.length > 0 && h('p', { class: 'muted s13' }, `Only companies in your industries are listed: ${data.industries.join(', ')}.`),
    h('div', { class: 'row' }, h('label', { class: 'label', for: 'yq' }, 'Search'), h('input', { id: 'yq', type: 'search', value: yv.search, oninput: (e) => { yv.search = e.target.value; draw(); } })), list);
  draw();
}

// ---- Activity --------------------------------------------------------------------------------
const RESULT = { offline: 'No internet connection. Not counted against any company', paused: 'Paused', connection_failure: 'The internet connection kept failing. Not counted against any company' };
// Why companies failed, in words. site: "the site", or the job board when the problem was the board's.
const WHY = { asleep: () => 'the computer went to sleep', down: (site) => `${site} had a problem`, refused: (site) => `${site} turned Job Alert away`,
  gone: () => 'the jobs page wasn\'t found', slow: (site) => `${site} didn\'t answer in time`, connection: (site) => `the connection to ${site} dropped`,
  unexpected: (site) => `${site} didn\'t send a list of jobs` };
const siteOf = (board) => board ? boardName(board) : 'the site';
const whyText = (g) => g?.why ? (WHY[g.why] || WHY.unexpected)(siteOf(g.board)) : 'the reason wasn\'t saved';
const FEW = 10, FIRST = 5;        // a reason with more than FEW companies shows the FIRST ones, then "Show all"
/** The pop-up beside "N failed" or "N skipped": every company that wasn't read, under the reason. */
function unreadInfo(r) {
  const refused = r.skipped_why?.length ? r.skipped_why : r.skipped_names?.length ? [{ names: r.skipped_names }] : [];
  const groups = [...(r.failed_why?.length ? r.failed_why : r.failed_names?.length ? [{ names: r.failed_names }] : []),
    ...refused.map((g) => ({ ...g, text: `${siteOf(g.board)} said "too many requests"` }))];
  if (!groups.length) return null;
  const all = new Set();              // the reasons opened with "Show all"
  return info(`Which companies weren't read and why: ${(r.failed || 0) + (r.skipped || 0)}`, (close, redraw) => h('div', { class: 'failed' },
    groups.map((g, i) => {
      const why = g.text || whyText(g);
      const names = [...g.names].sort((x, y) => x.localeCompare(y, 'en', { sensitivity: 'base' })), long = names.length > FEW;
      const more = long && h('button', { type: 'button', class: 'more', onclick: () => { if (!all.delete(i)) all.add(i); redraw(); } }, all.has(i) ? 'Show fewer' : `Show all ${names.length}`);
      return h('div', { class: 'reason' }, h('p', {}, h('span', { class: 'b' }, why.charAt(0).toUpperCase() + why.slice(1)), ` (${names.length})`),
        all.has(i) && more, h('ul', {}, (long && !all.has(i) ? names.slice(0, FIRST) : names).map((n) => h('li', {}, n))), !all.has(i) && more);
    }),
    h('p', { class: 'muted s13' }, 'Nothing to do: they\'re tried again at the next check.')));
}
const failedText = (r) => `${r.failed} failed${r.failed_why?.length ? ' after two tries' : ''}`;
function result(r) {
  if (r.status !== 'ok') return RESULT[r.status] || r.status;
  const bits = [r.emailed ? 'Emailed' : r.new ? '' : 'Nothing new'];
  if (r.skipped) bits.push(`${r.skipped} skipped (too many requests; tried next time)`);
  if (r.failed) bits.push(failedText(r));            // last: the ⓘ goes right after it
  return (r.skipped || r.failed || r.emailed ? bits : ['OK', ...bits]).filter(Boolean).join('. ');
}
/** The result with the ⓘ tied to its last word, so it never wraps to a line of its own. */
function resultCell(r) {
  const text = result(r), btn = r.status === 'ok' && (r.failed || r.skipped) && unreadInfo(r);
  if (!btn) return text;
  const cut = text.lastIndexOf(' ') + 1;
  return [text.slice(0, cut), h('span', { class: 'nowrap' }, text.slice(cut), btn)];
}
export async function activity(main, ctx) {
  const data = await get('activity'), s = ctx.state;
  ctx.title('Activity');
  const ok = (w) => data.runs.find((r) => r.where === w && r.status === 'ok' && !r.only), mine = ok('laptop'), cloud = ok('cloud');
  const runs = h('div', { class: 'scroll' });
  const cols = [{ label: 'Finished', key: (r) => done(r), first: 'desc', descText: 'newest first', ascText: 'oldest first' },
    { label: 'Where', key: place },
    { label: 'Companies checked', key: (r) => r.to ? '' : r.checked ?? 0, first: 'desc', descText: 'most first', ascText: 'fewest first' },
    { label: 'New jobs', key: (r) => r.status === 'ok' ? r.new : '', first: 'desc', descText: 'most first', ascText: 'fewest first' },
    { label: 'Result', key: (r) => r.to ? `Updated to ${r.to}` : result(r) }];
  const rows = [...data.runs, ...data.updates].sort((a, b) => done(b).localeCompare(done(a)));
  const updated = (u) => h('tr', { class: 'updated' }, h('td', { class: 'nowrap' }, u.by && h('span', { class: 'muted' }, 'By '), when(u.at)), h('td', {}, 'Computer'),
    h('td', { colspan: 3 }, h('span', { class: 'b' }, `Job Alert was updated to version ${u.to}`), ` (from ${u.from})`));
  const drawRuns = () => fill(runs, data.runs.length ? h('table', {}, sortHead(cols, av.sort, drawRuns),
    h('tbody', {}, sortRows(rows, cols, av.sort).map((r) => r.to ? updated(r) : h('tr', {}, h('td', { class: 'nowrap' }, when(done(r)), r.finished && new Date(r.finished) - new Date(r.at) > LONG_MS && h('div', { class: 'muted s13' }, `started ${when(r.at)}`)), h('td', { class: r.only?.length ? '' : 'nowrap' }, place(r)), h('td', {}, String(r.checked ?? 0)), h('td', {}, r.status === 'ok' ? String(r.new) : '—'), h('td', {}, resultCell(r))))))
    : h('div', { class: 'empty' }, 'No checks yet.'));
  const card = (k, v, d) => h('section', { class: 'card' }, h('span', { class: 'muted s13' }, k), h('span', { class: 'big' }, v), h('span', { class: 's14' }, d));
  const usage = h('div', { class: 'stack' }, h('div', {}, button('Check this month\'s use', async () => {
    const m = await get('minutes'), pct = Math.round(100 * m.used / m.free);
    fill(usage, h('p', {}, h('span', { class: 'b' }, `${Math.round(m.used)} of ${m.free.toLocaleString('en-US')} `), `free minutes used this month by Job Alert (${pct}%). Resets ${shortDay(m.resets)}.`), bar(Math.min(1, m.used / m.free), 'Minutes used'));
  }, { busy: 'Asking GitHub…' })));
  fill(main, h('div', { class: 'row between' }, h('h1', { tabindex: -1 }, 'Activity'), checkNow(ctx)),
    s.check.running && h('section', { class: 'card' }, h('h2', {}, 'Checking now'), h('p', { class: 's14', role: 'status' }, s.check.total ? `${s.check.done} of ${s.check.total} companies` : 'Starting…'), bar(s.check.total ? s.check.done / s.check.total : 0, 'Check progress')),
    h('div', { class: 'cards' },
      card('Last check · this computer', mine ? when(done(mine)) : 'None yet', mine ? `${plural(mine.checked, 'company', 'companies')}, ${plural(mine.new, 'new job')}${mine.emailed ? ', emailed' : ''}.` : ''),
      data.storage === 'github' && card('Last cloud check', cloud ? when(done(cloud)) : 'None yet', cloud ? `${plural(cloud.checked, 'company', 'companies')}, ${plural(cloud.new, 'new job')}${cloud.skipped ? `. ${cloud.skipped} skipped because they block cloud checks; this computer checks those` : ''}.` : 'Runs once a night if this computer hasn\'t checked for 12 hours.'),
      card('Next check', data.paused ? 'Paused' : s.check.running ? 'Running now' : cap(nextCheck({ ...s, last_laptop: data.last_laptop })), data.paused ? 'Resume in Settings.' : `${data.hours === 1 ? 'Every hour' : `Every ${data.hours} hours`} while this computer is on. Change it in Settings.`)),
    data.storage === 'github' && h('section', { class: 'card' }, h('h2', {}, 'GitHub\'s free cloud minutes'), h('p', { class: 's14' }, 'The cloud check and the emails use GitHub\'s free monthly minutes. Job Alert uses a small share. You\'re warned if less than 10% is left.'), usage),
    h('h2', {}, 'Recent checks and updates'),
    runs,
    data.sync_failures && data.sync_failures.length > 0 && h('section', {}, h('h2', {}, 'Syncs that didn\'t finish'),
      h('p', { class: 'muted s14' }, 'Changes stay on this computer and are sent at the next sync.'),
      h('ul', {}, data.sync_failures.map((f) => h('li', { class: 's14' }, when(f.at), ' · ', f.status === 'offline' ? 'GitHub couldn\'t be reached' : `GitHub didn't take the changes${f.detail ? ` (${f.detail})` : ''}`)))));
  drawRuns();
}
const av = { sort: { by: '', dir: 'asc' } };
const cap = (t) => t.charAt(0).toUpperCase() + t.slice(1);
