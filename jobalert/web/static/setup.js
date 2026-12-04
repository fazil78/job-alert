// Setup (both paths), connecting GitHub later, switching storage, replacing the token.
import { h, fill, get, post, toast, oops, button, banner, bar, outside, select, shortDay, plural, wait, newId } from './lib.js';
import { searchForm, fitForm, loadForm, saveSearch, saveFit, hoursText } from './settings.js';

const NAMES = ['Your search', 'Where to keep your jobs', 'Connect GitHub', 'Email alerts', 'First run'];
const WHAT = ['Job titles, experience, location, and the words that make a job a good fit.', 'On this computer only, or in GitHub for email alerts and more.', 'Only if you chose GitHub. About 10 minutes, with step-by-step help.', 'Only with GitHub. We send a test email and you confirm it arrived.', 'Job Alert checks every company once. You can watch progress.'];
// a starting point for a designer's search; everything can be changed
const START = { titles: ['ux designer', 'product designer', 'ux/ui designer', 'interaction designer', 'experience designer'],
  exclude: ['intern', 'ux researcher', 'ux writer', 'content designer', 'graphic', 'visual', 'brand', 'motion'],
  fit: ['B2B', 'B2C', 'SaaS', 'complex workflows', 'design systems', 'user research', 'enterprise', 'payments'],
  common: ['user flows', 'wireframes', 'journey maps', 'end to end', 'problem solving', 'intuitive'],
  industries: ['Travel & hospitality', 'Finance & fintech', 'Software & internet'] };
const go = (to) => { location.hash = to; };

// how the GitHub steps are being used: setup | join (second computer) | switch (from Settings)
let mode = 'setup', startOver = false, draft = null;

function page(main, ctx, at, saved, heading, ...kids) {
  ctx.title(heading);
  main.className = 'narrow';
  fill(main, mode !== 'switch' && at > 0 && h('ol', { class: 'progress', 'aria-label': 'Setup steps' }, NAMES.map((n, i) => {
      const skipped = at === 5 && ctx.state.setup.storage === 'local' && (i === 2 || i === 3);      // only used with GitHub
      return h('li', { class: skipped ? '' : i + 1 < at ? 'done' : i + 1 === at ? 'now' : '', 'aria-current': i + 1 === at ? 'step' : undefined }, `${skipped ? '–' : i + 1 < at ? '✓' : i + 1} ${n}${skipped ? ': not needed' : ''}`);
    })),
    saved && h('span', { class: 'muted s14' }, saved), h('h1', { tabindex: -1 }, heading), kids);
}
const back = (to) => h('a', { class: 'button', href: to }, 'Back');
const buttons = (...kids) => h('div', { class: 'row between' }, kids);

export async function setup(main, ctx, step) {
  const st = ctx.state.setup;
  if (!['switch', 'replace'].includes(mode) && st.done && step !== 'first-run') return go('#/jobs');
  return (({ '': welcome, search, fit, often, where, account, repository, token, email, 'first-run': firstRun })[step] || welcome)(main, ctx);
}
// where to continue
function nextStep(st) {
  if (st.saved >= 5) return 'first-run';
  if (st.saved >= 4) return 'first-run';
  if (st.saved === 3) return 'email';
  if (st.saved === 2) return st.storage === 'github' ? (st.repo ? 'token' : st.user ? 'repository' : 'account') : 'first-run';
  if (st.saved === 1) return 'where';
  return 'search';
}
async function welcome(main, ctx) {
  const st = ctx.state.setup;
  mode = 'setup'; startOver = false;
  const note = st.saved ? `Setup · milestone${st.saved > 1 ? `s 1–${st.saved}` : ' 1'} saved` : 'Setup · nothing saved yet';
  page(main, ctx, 0, note, 'Set up Job Alert',
    h('p', {}, 'Job Alert checks company career pages every 2 hours and shows you new jobs that fit you. It can email you too. Setup has up to five milestones. Each one is saved as soon as it\'s done, so you can stop at any point and pick up where you left off.'),
    h('section', { class: 'card' }, h('ol', { class: 'milestones' }, NAMES.map((n, i) => h('li', {}, h('span', { class: 'num' }, i < st.saved ? '✓' : String(i + 1)), h('div', {}, h('h2', {}, n), h('p', { class: 'muted s14' }, WHAT[i])))))),
    h('p', { class: 'muted s14' }, 'About 5 minutes, or 15 if you choose GitHub for email alerts and the other extras.'),
    h('div', { class: 'row' }, button(st.saved ? 'Continue setup' : 'Start setup', () => go(`#/setup/${nextStep(st)}`), { class: 'primary' }),
      !st.saved && button('I already use Job Alert on another computer', () => { mode = 'join'; go('#/setup/token'); })),
    !st.saved && importCard(ctx));
}
function importCard(ctx) {
  const file = h('input', { type: 'file', accept: '.json,application/json', class: 'hidden', tabindex: -1, 'aria-hidden': 'true', onchange: async () => {
    try { await post('import_settings', { data: JSON.parse(await file.files[0].text()) }); draft = null; toast('Settings loaded. Look through them as you go.'); go('#/setup/search'); } catch (e) { oops(e instanceof SyntaxError ? new Error('That file isn\'t a Job Alert settings file.') : e); }
    file.value = '';
  } });
  return h('p', { class: 's14' }, 'Did a friend send you their settings? ', h('button', { class: 'link', onclick: () => file.click() }, 'Start from their file'), file);
}

// ---- milestone 1
async function form() {
  if (draft) return draft;
  draft = await loadForm();
  const { filters: f, scoring: s } = draft;
  if (!f.titles.length) {
    f.titles = [...START.titles];
    if (!f.title_exclude.length) f.title_exclude = [...START.exclude];
    if (!s.fit_words.length) s.fit_words = [...START.fit];
    if (!s.common_words.length) s.common_words = [...START.common];
    if (!s.industries.length) s.industries = START.industries.filter((i) => draft.industries.includes(i));
    f.location.unknown = 'drop';
  }
  return draft;
}
async function search(main, ctx) {
  const d = await form();
  ctx.typing = true;
  page(main, ctx, 1, 'Milestone 1 of 5 · Part 1 of 3', 'What you\'re looking for', h('p', { class: 'muted s14' }, 'A designer\'s search is filled in to start from. Change anything; you can also change it later in Settings.'), searchForm(d),
    buttons(back('#/setup'), button('Next: what makes a good fit', async () => { await saveSearch(d); go('#/setup/fit'); }, { class: 'primary' })));
}
async function fit(main, ctx) {
  const d = await form();
  ctx.typing = true;
  page(main, ctx, 1, 'Milestone 1 of 5 · Part 2 of 3', 'What makes a good fit', h('p', { class: 'muted s14' }, 'These decide the order jobs appear in. You can keep editing these lists for your whole search.'), fitForm(d),
    buttons(back('#/setup/search'), button('Next: how often to check', async () => { await saveFit(d); go('#/setup/often'); }, { class: 'primary' })));
}
async function often(main, ctx) {
  const d = await form();
  page(main, ctx, 1, 'Milestone 1 of 5 · Part 3 of 3', 'How often to check',
    h('section', { class: 'card' }, h('div', { class: 'field' }, h('label', { for: 'hours' }, 'Check for new jobs'), h('div', {}, select(d.hours.map((x) => [x, hoursText(x)]), d.app.fetch_every_hours, (v) => { d.app.fetch_every_hours = v; }, { id: 'hours' }))),
      h('p', { class: 'muted s14' }, 'Job Alert checks quietly in the background while your computer is on. You don\'t need to keep the app open.')),
    buttons(back('#/setup/fit'), h('div', { class: 'row' }, h('span', { class: 'muted s13' }, 'Saves milestone 1.'), button('Save and continue', async () => {
      await saveSearch(d); await saveFit(d);
      await post('save_settings', { section: 'app', changes: { fetch_every_hours: d.app.fetch_every_hours } });
      await post('setup_save', { milestone: 1, timezone_name: Intl.DateTimeFormat().resolvedOptions().timeZone });
      await ctx.refreshState(); go('#/setup/where');
    }, { class: 'primary' }))));
}

// ---- milestone 2
const WAYS = [['local', 'On this computer only: no account needed', 'The simplest option.', 'What you get:', ['Checks for new jobs in the background while your computer is on', 'See everything in the app: your jobs, statuses and notes', 'Nothing about you leaves this computer']],
  ['github', 'In GitHub: free, about 10 minutes to set up', 'GitHub is a free online service for storing files. You don\'t need to know how to code. We guide every step.', 'Everything above, plus:', ['An email as soon as new jobs that fit you are found', 'A job check each night, even while your computer is off or asleep', 'The same job list, statuses and notes on every computer you use', 'A way to go back to an earlier version of your list if something goes wrong', 'Your list stays safe if your computer is lost or replaced']]];
async function where(main, ctx) {
  let chosen = ctx.state.setup.storage;
  const foot = h('div', { class: 'row' }), n = newId();
  const draw = () => fill(foot, chosen && [h('span', { class: 'muted s13' }, 'Saves milestone 2.'), button(chosen === 'github' ? 'Save and connect GitHub' : 'Save and start the first run', async () => {
    await post('setup_save', { milestone: 2, storage: chosen });
    if (chosen === 'local') { await post('first_run'); await ctx.refreshState(); go('#/setup/first-run'); } else { await ctx.refreshState(); go('#/setup/account'); }
  }, { class: 'primary' })]);
  page(main, ctx, 2, 'Milestone 2 of 5', 'Where should Job Alert keep your job list?', h('p', { class: 'muted s14' }, 'You can change this later and bring your jobs with you.'),
    h('fieldset', {}, h('legend', { class: 'hidden' }, 'Where to keep your job list'), WAYS.map(([id, t, sub, label, points]) => h('label', { class: 'choice' }, h('input', { type: 'radio', name: n, checked: chosen === id, onchange: () => { chosen = id; draw(); } }),
      h('div', { class: 'stack' }, h('h2', {}, t), h('p', { class: 'muted s14' }, sub), h('p', { class: 'b s14' }, label), h('ul', { class: 'points s14' }, points.map((p) => h('li', {}, p))))))),
    buttons(back('#/setup/often'), foot));
  draw();
}

// ---- milestone 3: GitHub
const githubNote = (part) => mode === 'switch' ? `Connect GitHub, part ${part} of 3` : `Milestone 3 of 5 · Connect GitHub, part ${part} of 3`;
async function account(main, ctx) {
  let choice = ctx.state.setup.user ? 'yes' : '';
  const more = h('div', { class: 'stack g16' }), id = newId();
  const draw = () => fill(more, choice === 'no' && h('section', { class: 'card' }, h('h2', {}, 'Create a free GitHub account'), h('ol', { class: 'steps s14' }, h('li', {}, outside('https://github.com/signup', 'Open GitHub\'s sign-up page'), '.'), h('li', {}, 'Enter the email address where you want job alerts.'), h('li', {}, 'Choose a username and password, and enter the code GitHub emails you.'), h('li', {}, 'Pick the Free plan if asked. Skip any other questions.'), h('li', {}, 'Come back to this tab.'))),
    choice && h('section', { class: 'card' }, h('div', { class: 'field' }, h('label', { for: id }, 'Your GitHub username'), input, h('span', { class: 'muted s13' }, 'Shown at the top right of github.com once you\'re signed in.')), h('div', { class: 'row' }, button('Save and continue', async () => {
      const user = input.value.trim().replace(/^@/, '');
      if (!/^[A-Za-z0-9][A-Za-z0-9-]{0,38}$/.test(user)) throw new Error('Type your GitHub username: letters, numbers and dashes only.');
      await post('setup_save', { milestone: 0, user }); await ctx.refreshState(); go('#/setup/repository');
    }, { class: 'primary' }), h('span', { class: 'muted s13' }, 'Saved, so you won\'t be asked again.'))));
  const input = h('input', { id, type: 'text', autocomplete: 'off', value: ctx.state.setup.user || '', placeholder: 'e.g. jane-designs' });
  page(main, ctx, 3, githubNote(1), 'Do you have a GitHub account?', h('p', {}, 'Your job list is stored in a private space on GitHub, and GitHub sends your alert emails. A free account is all you need.'),
    h('div', { class: 'row' }, h('button', { onclick: () => { choice = 'yes'; draw(); } }, 'Yes, I have one'), h('button', { onclick: () => { choice = 'no'; draw(); } }, 'No, help me create one')), more, buttons(back(mode === 'switch' ? '#/switch-github' : '#/setup/where')));
  draw();
}
async function repository(main, ctx) {
  const st = ctx.state.setup, user = st.user || '', id = newId();
  const input = h('input', { id, type: 'text', autocomplete: 'off', value: st.repo || (user ? `${user}/job-alert-data` : '') });
  const url = `https://github.com/new?${new URLSearchParams({ name: 'job-alert-data', visibility: 'private', description: 'My Job Alert data', ...(user ? { owner: user } : {}) })}`;
  page(main, ctx, 3, githubNote(2), 'Create your private repository', h('p', {}, 'A repository is a private space on GitHub. Yours keeps your jobs, statuses and notes. Job Alert adds the rest, including the check that runs when your computer is off.'),
    h('section', { class: 'card' }, h('ol', { class: 'steps s14' }, h('li', {}, 'Click the button below. GitHub opens with the details filled in.'), h('li', {}, 'Keep the name ', h('b', {}, 'job-alert-data'), ', or choose your own.'), h('li', {}, 'Make sure ', h('b', {}, 'Private'), ' is selected. Your notes are stored here.'), h('li', {}, 'Leave everything else off: no README, no template.'), h('li', {}, 'Click ', h('b', {}, 'Create repository'), ', then come back to this tab.')),
      h('div', {}, outside(url, 'Create my repository on GitHub', { class: 'button primary' })),
      h('div', { class: 'field' }, h('label', { for: id }, 'Your repository'), input, h('span', { class: 'muted s13' }, 'Change this only if you chose another name.'))),
    buttons(back('#/setup/account'), button('I\'ve created it: continue', async () => {
      const repo = cleanRepo(input.value);
      await post('setup_save', { milestone: 0, repo }); await ctx.refreshState(); go('#/setup/token');
    }, { class: 'primary' })));
}
function cleanRepo(text) {
  const repo = text.trim().replace(/^https?:\/\/github\.com\//, '').replace(/(\.git)?\/?$/, '');
  if (!/^[A-Za-z0-9][A-Za-z0-9-]*\/[A-Za-z0-9._-]+$/.test(repo)) throw new Error('It should read username/job-alert-data.');
  return repo;
}
function tokenSteps(repo) {
  const user = repo.split('/')[0];
  const url = `https://github.com/settings/personal-access-tokens/new?${new URLSearchParams({ name: 'Job Alert', description: 'Lets Job Alert keep my job list', expires_in: '365', contents: 'write', workflows: 'write', actions: 'read', ...(user ? { target_name: user } : {}) })}`;
  return h('ol', { class: 'steps s14' }, h('li', {}, outside(url, 'Open GitHub\'s new-token page'), '. Most of it is filled in.'), h('li', {}, 'Check the name, and choose an expiry of up to 1 year. We remind you 3 weeks before it runs out.'),
    h('li', {}, 'Under ', h('b', {}, 'Repository access'), ', choose ', h('b', {}, 'Only select repositories'), ' and pick ', h('b', {}, repo.split('/')[1] || 'job-alert-data'), '.'),
    h('li', {}, 'Under ', h('b', {}, 'Permissions'), ', check that it says: Contents, Read and write; Workflows, Read and write; Actions, Read-only.'), h('li', {}, 'Click ', h('b', {}, 'Generate token'), ', copy it, and paste it below.'));
}
async function token(main, ctx) {
  const st = ctx.state.setup, a = newId(), b = newId(), result = h('div', { class: 'stack g12', role: 'status' });
  const repo = h('input', { id: a, type: 'text', autocomplete: 'off', value: st.repo || '', placeholder: 'username/job-alert-data' });
  const key = h('input', { id: b, type: 'password', autocomplete: 'off', placeholder: 'Paste token here' });
  page(main, ctx, 3, githubNote(3), 'Give Job Alert a key to your repository', h('p', {}, 'An access token is a key that only opens this one repository, nothing else in your GitHub account. It stays in your computer\'s keychain and is never saved in the repository.'),
    mode === 'join' && banner('info', 'Use the same repository as on your other computer. Make a new token for this computer; don\'t reuse the old one.'),
    h('section', { class: 'card' }, tokenSteps(st.repo || ''), h('div', { class: 'field' }, h('label', { for: a }, 'Repository'), repo), h('div', { class: 'field' }, h('label', { for: b }, 'Access token'), key),
      h('div', {}, button('Check the token', async () => {
        fill(result, h('p', { class: 's14' }, 'Asking GitHub…'));
        let r;
        try { r = await post('check_token', { repo: cleanRepo(repo.value), token: key.value }); } catch (e) { r = { ok: false, message: e.message }; }
        if (!r.ok) return fill(result, banner('bad', r.message));
        fill(result, banner('ok', `The token works. It can read and update ${cleanRepo(repo.value)}${r.expires ? `, and expires on ${shortDay(r.expires)}` : ''}.`),
          h('div', { class: 'row' }, button(mode === 'switch' ? 'Connect' : 'Save and continue', () => connect(ctx, main, cleanRepo(repo.value), key.value), { class: 'primary' }),
            h('span', { class: 'muted s13' }, mode === 'switch' ? 'This can take a minute.' : 'Saves milestone 3. If this repository already has your settings and jobs, they\'re loaded.')));
      })), result),
    buttons(back(mode === 'join' ? '#/setup' : '#/setup/repository')));
}
async function connect(ctx, main, repo, key) {
  const was = mode;
  let r;
  try { r = await post('connect_github', { repo, token: key, start_over: startOver }); } catch (e) { return was === 'switch' ? failed(main, ctx, e.message) : oops(e); }
  draft = null;
  await post('setup_save', { milestone: 0, repo });
  await ctx.refreshState();
  if (r.message) toast(r.message);
  if (was === 'switch') {
    mode = 'setup';
    if (r.needs_search) return go('#/setup');
    toast('Your job list is now kept in GitHub.');
    return go('#/settings');
  }
  if (was === 'join') {
    if (r.needs_search) { toast('That repository has no settings yet, so set up your search.'); mode = 'setup'; return go('#/setup/search'); }
    await post('setup_save', { milestone: 4, storage: 'github', timezone_name: '' });
    await post('first_run'); await ctx.refreshState();
    return go('#/setup/first-run');
  }
  if (r.needs_search) return go('#/setup/search');
  go('#/setup/email');
}

// ---- milestone 4
async function email(main, ctx) {
  const more = h('div', { class: 'stack g16', role: 'status' });
  const send = button('Send a test email', async () => {
    await post('send_test'); send.textContent = 'Send another test';
    fill(more, h('section', { class: 'card' }, h('p', {}, 'Sent. Look for an email titled ', h('b', {}, '"Job Alert: test notification"'), '. It usually takes a minute or two; GitHub is sometimes slower.'), h('h2', {}, 'Did it arrive?'),
      h('div', { class: 'row' }, h('button', { onclick: yes }, 'Yes, I got it'), h('button', { onclick: no }, 'No, nothing yet'))));
  }, { class: 'primary' });
  const start = async () => { await post('setup_save', { milestone: 4 }); await post('first_run'); await ctx.refreshState(); go('#/setup/first-run'); };
  const yes = () => fill(more, banner('ok', 'Alerts are working. You\'ll get one email after each check that finds new jobs, and none when there\'s nothing new.'), h('div', { class: 'row' }, button('Save and start the first run', start, { class: 'primary' }), h('span', { class: 'muted s13' }, 'Saves milestone 4.')));
  const no = () => fill(more, h('section', { class: 'card' }, h('h2', {}, 'Let\'s find it'), h('ol', { class: 'steps s14' }, h('li', {}, 'Wait 5 minutes, then check your spam or promotions folder. If it\'s there, mark it "Not spam".'), h('li', {}, 'On GitHub, open ', outside('https://github.com/settings/notifications', 'notification settings'), ' and make sure email is turned on for "Participating, @mentions and custom".'),
    h('li', {}, 'Check that ', outside('https://github.com/settings/emails', 'the email on your GitHub account'), ' is yours and confirmed.'), h('li', {}, 'Open your repository\'s ', outside(`https://github.com/${ctx.state.repo}/actions`, 'Actions page'), '. If GitHub asks, press the button to turn workflows on.')), h('p', { class: 's14' }, 'Then press "Send another test" above.'), h('div', {}, button('Continue without email for now', start))));
  page(main, ctx, 4, 'Milestone 4 of 5', 'Make sure alerts reach you', h('p', {}, 'Alerts come from GitHub (notifications@github.com) to the email on your GitHub account. Let\'s send a test.'), h('div', {}, send), more);
}

// ---- milestone 5
async function firstRun(main, ctx) {
  const status = h('section', { class: 'card', role: 'status' });
  let alive = true;
  ctx.leave(() => { alive = false; });
  if (ctx.state.setup.saved < 5) await post('first_run').catch(oops);
  page(main, ctx, 5, 'Milestone 5 of 5', 'Checking every company for the first time', h('p', {}, 'This first check reads every job at every company, so it takes longer than later ones: about 10 to 20 minutes. You can close this page. It keeps going.'), status,
    h('section', { class: 'card' }, h('h2', {}, 'What happens next'), h('ul', { class: 'points s14' }, h('li', {}, `When it finishes, your matches are ready in the app.${ctx.state.storage === 'github' ? ' You also get one email with your top 15.' : ''}`), h('li', {}, 'These first jobs are labelled "Shown because the company was just added", since some were posted before today.'), h('li', {}, 'From then on, only jobs that are new since the last check are added.'), h('li', {}, 'To open this page any time: on a Mac, press Command + Space and type Job Alert; on Linux, use your app menu.'))),
    h('div', {}, button('Open my job list', async () => { await post('finish_setup'); mode = 'setup'; await ctx.refreshState(); go('#/jobs'); }, { class: 'primary' })));
  (async () => {
    while (alive) {
      try {
        const r = await get('first_run_state'), c = r.check;
        if (!alive) return;
        const last = r.last;
        if (c.running) fill(status, h('p', { class: 'big' }, c.total ? `About ${Math.round(100 * c.done / c.total)}% done` : 'Starting…'), c.total > 0 && h('p', { class: 's14' }, `${c.done} of ${c.total} companies`), bar(c.total ? c.done / c.total : 0, 'First run progress'), h('p', { class: 's14' }, `${plural(r.found, 'matching job')} found so far.`));
        else if (r.finished) { fill(status, h('p', { class: 'big' }, 'Your job list is ready'), h('p', { class: 's14' }, `${plural(r.found, 'matching job')} found.`)); return; }
        else fill(status, h('p', { class: 'big' }, last && last.status === 'offline' ? 'Waiting for the internet' : 'Starting…'), h('p', { class: 's14' }, last && last.status === 'offline' ? 'This computer seems to be offline. The check starts by itself when it\'s back.' : 'The check starts within a minute.'));
      } catch (e) { /* tried again */ }
      await wait(4000);
    }
  })();
}

// ---- later: replacing the token, switching storage
export async function replaceToken(main, ctx) {
  ctx.title('Replace token');
  main.className = 'narrow';
  const id = newId(), key = h('input', { id, type: 'password', autocomplete: 'off', placeholder: 'Paste token here' }), result = h('div', { role: 'status' });
  fill(main, h('a', { class: 's14', href: '#/settings' }, '← Settings'), h('h1', { tabindex: -1 }, 'Replace your access token'), h('section', { class: 'card' }, tokenSteps(ctx.state.repo), h('div', { class: 'field' }, h('label', { for: id }, 'Access token'), key),
    h('div', {}, button('Check and save', async () => {
      fill(result, h('p', { class: 's14' }, 'Asking GitHub…'));
      try { const r = await post('replace_token', { token: key.value }); key.value = ''; ctx.forgetGithub(); fill(result, banner('ok', `The new token works${r.expires ? ` and expires on ${shortDay(r.expires)}` : ''}. It's saved. You can delete the old one on GitHub. ${r.message}`)); } catch (e) { fill(result, banner('bad', e.message)); }
    }, { class: 'primary' })), result));
}
function keepOrStart(label, move, moveText, set) {
  const n = newId();
  return h('fieldset', {}, h('legend', {}, 'What should happen to your jobs?'), [[false, move, moveText], [true, 'Start over from scratch', label]].map(([v, t, d]) => h('label', { class: 'choice' }, h('input', { type: 'radio', name: n, checked: v === false, onchange: () => set(v) }), h('div', {}, h('span', { class: 'b' }, t), h('p', { class: 'muted s14' }, d)))));
}
export async function switchGithub(main, ctx) {
  ctx.title('Keep your job list in GitHub?');
  main.className = 'narrow';
  mode = 'switch'; startOver = false;
  fill(main, h('section', { class: 'card' }, h('h1', { tabindex: -1 }, 'Keep your job list in GitHub?'), h('p', { class: 'b s14' }, 'What you get:'), h('ul', { class: 'points s14' }, WAYS[1][4].map((x) => h('li', {}, x))),
    keepOrStart('An empty job list in GitHub, and you set up your search again. Your list on this computer is kept aside as a backup.', 'Bring them to GitHub', 'Jobs, statuses, notes and settings are copied up once GitHub is connected.', (v) => { startOver = v; }),
    h('p', { class: 's14' }, 'Next we guide you through connecting GitHub, about 10 minutes. Until it\'s done, nothing changes.'), h('div', { class: 'row' }, h('a', { class: 'button', href: '#/settings' }, 'Cancel'), button('Connect GitHub', () => go('#/setup/account'), { class: 'primary' }))));
}
function failed(main, ctx, message) {
  fill(main, h('section', { class: 'card' }, h('h1', { tabindex: -1 }, 'Couldn\'t connect to GitHub'), banner('bad', message),
    h('div', { class: 'row' }, button('Try connecting again', () => token(main, ctx), { class: 'primary' }), h('a', { class: 'button', href: '#/jobs' }, 'Keep things as they are')),
    h('p', { class: 's14' }, 'Or start over on this computer with an empty job list. Your current list is kept aside as a backup.'), h('div', {}, button('Start over on this computer', async () => { await post('start_over'); startedOver(main, ctx); }))));
  main.querySelector('h1').focus();
}
function startedOver(main, ctx) {
  draft = null; mode = 'setup';
  fill(main, h('section', { class: 'card' }, h('h1', { tabindex: -1 }, 'Starting over on this computer'), h('p', {}, 'Your job list is now empty and kept on this computer only. Set up your search to start finding jobs.'), h('div', {}, button('Set up my search', async () => { await ctx.refreshState(); go('#/setup/search'); }, { class: 'primary' }))));
}
export async function switchLocal(main, ctx) {
  ctx.title('Keep your job list on this computer only?');
  main.className = 'narrow';
  let over = false;
  const unreachable = () => fill(main, h('section', { class: 'card' }, h('h1', { tabindex: -1 }, 'We can\'t reach your job list on GitHub'), h('p', {}, 'Either the internet is down, or Job Alert\'s key to your repository has expired or been removed. So your jobs can\'t be brought to this computer right now.'),
    h('h2', {}, 'Fix GitHub access'), h('p', { class: 's14' }, 'Create a new key on GitHub and paste it in. Then switch again.'), h('div', {}, h('a', { class: 'button primary', href: '#/replace-token' }, 'Fix GitHub access')),
    h('h2', {}, 'Start over on this computer'), h('p', { class: 's14' }, 'An empty job list, and you set up your search again. Your GitHub repository is left as it is.'), h('div', { class: 'row' }, button('Start over on this computer', async () => { await post('switch_to_local', { start_over: true }); startedOver(main, ctx); }), h('a', { class: 'button', href: '#/settings' }, 'Cancel'))));
  fill(main, h('section', { class: 'card' }, h('h1', { tabindex: -1 }, 'Keep your job list on this computer only?'), h('p', { class: 'b s14' }, 'You\'ll stop getting:'), h('ul', { class: 'points s14' }, ['Email alerts. You\'ll check the app yourself', 'Job checks while your computer is off or asleep', 'The same list on your other computers', 'A way to go back to an earlier version'].map((x) => h('li', {}, x))),
    keepOrStart('An empty job list, and you set up your search again.', 'Bring them to this computer', 'Jobs, statuses, notes and settings are copied here.', (v) => { over = v; }),
    h('p', { class: 's14' }, 'Your GitHub repository is left as it is, and its nightly check keeps running for any other computer you use. If you don\'t need it any more, delete the repository on GitHub.'), h('div', { class: 'row' }, h('a', { class: 'button', href: '#/settings' }, 'Cancel'), button('Switch', async () => {
      const r = await post('switch_to_local', { start_over: over });
      if (!r.ok) return unreachable();
      if (over) return startedOver(main, ctx);
      await ctx.refreshState();
      fill(main, h('section', { class: 'card' }, h('h1', { tabindex: -1 }, 'Your job list is now on this computer only'), r.note && banner('', r.note), h('p', {}, `All ${plural(r.jobs, 'job')}, their statuses and notes were brought over. Job Alert keeps checking in the background while this computer is on.`), h('div', {}, h('a', { class: 'button primary', href: '#/jobs' }, 'Back to jobs'))));
    }, { class: 'primary' }))));
}
