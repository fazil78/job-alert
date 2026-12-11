# Instructions for Claude

Job Alert reads companies' job pages on the person's own computer and lists the jobs that fit them. Plain words, short answers: the person may not write code.

## Rules

- Never work around a site that blocks automated visits (403, bot checks, CAPTCHAs). Say so; the company stays on the Check yourself page.
- Never ask for, print or store the person's access token.
- Don't edit the person's data folder or data repository by hand, and don't change their settings without asking.
- Be gentle: one request at a time while you test, and stop on "too many requests" (429).

## How the code is laid out

- `domain/` plain data, `core/` rules (no network or files), `adapters/` the outside world, `app/` what Job Alert does, `web/` the screens. Imports only point inwards: adapters never import `app/`.
- A reader turns one company's job list into `Job` objects. Job boards used by many companies are in `jobalert/adapters/readers/boards/` and `platforms/`; one company's own site goes in `employers/`.

## Help with a company that needs a reader

1. Open its careers page and find where the job list comes from (look at the page's network requests).
2. If that is a job board Job Alert already reads (see `boards/` and `platforms/`), no code is needed. In the app: Companies, remove the company, then add the job board's own address.
3. Otherwise write `jobalert/adapters/readers/employers/<name>.py`:
   - copy the shape of a short reader there, for example `boards/lever.py`;
   - register it with `@reader("<name>", searches=...)` (the choices are explained in `readers/registry.py`);
   - make requests only through `adapters/http.py`;
   - import the module in that package's `__init__.py`;
   - if the list has no descriptions, add a `@details` function (`readers/details.py`).
4. Try it: `python3 -c "from jobalert.adapters.readers import get_reader; print(get_reader('<name>')('<config>', 'designer')[:3])"`. Check that titles, links, places and the job count match the site.
5. Run the same thing twice: job ids must not change between runs.
6. Send it as a pull request (see below), so the next app update includes it. A change made only on their computer is lost at the next update.

## If a whole job board stops working

Several companies in Needs attention with the same job board usually means the board changed. Compare one live response with what the reader expects, fix the reader, and check two other companies on that board.

## Add a company for everyone

Just for this person? In the app: Companies, Add a company. No code needed.

For everyone, add one row to `jobalert/adapters/catalog/shared_list.csv`, copying the shape of a row that uses the same job board (search the file for its `source`, e.g. `workday`):
- `status` is `ready`; `source` and `source_detail` say which reader and how to reach the company's list;
- `industry` must be one already used in the file;
- `design_filings_3y` is `0` unless you know the company's H-1B design filings;
- `rank` is one more than the last row's.

Check it reads: `.venv/bin/python -c "from jobalert.adapters.readers import get_reader; print(len(get_reader('<source>')('<source_detail>', 'designer')))"`, and that the count looks right against the site.

## Before sending any change: run the tests

Set up once, in the repository folder:

```bash
python3 -m venv .venv && .venv/bin/pip install -q --upgrade pip && .venv/bin/pip install -q -e .
```

Then, after every change:

```bash
.venv/bin/python -W ignore -m unittest discover -s tests
```

It must end with `OK`. If a test fails, fix the change, not the test. The exceptions are a test that checks the exact thing you meant to change; say which one in the pull request and why.
- `test_architecture` fails when an import points the wrong way (see the layout above).
- `test_reader_samples` replays saved recordings of real job sites. If a site changed, say so in the pull request; don't re-record or edit `tests/samples/`.
- Never edit `tests/compat/`: it holds data from earlier versions that must stay readable.
- The app supports Python 3.9: no `match`, no `X | Y` type hints, no other 3.10+ syntax.

## Send it as a pull request

The maintainer reviews it and puts it in the next app update. Use `gh` (ask the person to run `gh auth login` if it isn't signed in; never handle the token yourself):

```bash
gh repo fork --clone=false --remote
git checkout -b <short-name>
git add -A && git commit -m "<what changed>"
git push -u origin <short-name>
gh pr create --fill
```

In the description: what changed and why, which companies or sites you checked by hand, and the last line of the test run (`OK`, and the number of tests).

Don't change the version number, `install.py`, `template/` or anything about updates unless the person asked for exactly that. Don't include anything personal: names, emails, tokens, their jobs or settings.
