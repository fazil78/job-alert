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
6. Give the person the changed files as a pull request to this repository, so the next app update includes it. A change made only on their computer is lost at the next update.

## If a whole job board stops working

Several companies in Needs attention with the same job board usually means the board changed. Compare one live response with what the reader expects, fix the reader, and check two other companies on that board.
