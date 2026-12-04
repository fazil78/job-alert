"""
Reader registry.

Every reader is a function  read(config, query, company) -> list[Job]  registered under the
`source` name used in data/shared_list.csv:

    @reader("greenhouse", searches=False)
    def read(slug, query, company=""):
        ...

searches       True if the site runs the search itself: read_titles() calls it once per title.
               False if the reader always gets the full job list: it's called once with "".
all_titles     True if read() takes the whole list of titles at once (the sitemap reader,
               which opens one page per job and must not repeat that per title).
accepts_seen   True if read() takes seen=<job URLs already stored>, so it can skip pages it
               already read (the sitemap reader).

`config` is the company's `source_detail`: a plain string (a board slug or URL) or, for
platform readers, a JSON object. read() below turns it into the right form and calls the
reader. To add a job system, add one module that registers a reader and import it in its
package's __init__.
"""
import json
from dataclasses import dataclass


@dataclass(frozen=True)
class _Entry:
    fn: object
    searches: bool
    accepts_seen: bool
    all_titles: bool = False


_READERS = {}


def reader(name, searches=True, accepts_seen=False, all_titles=False):
    """Decorator: register a reader function under `name`."""
    def register(fn):
        if name in _READERS:
            raise ValueError(f"two readers registered as {name!r}")
        _READERS[name] = _Entry(fn, searches, accepts_seen, all_titles)
        return fn
    return register


def _entry(name):
    try:
        return _READERS[name]
    except KeyError:
        raise ValueError(f"no reader for source {name!r}") from None


def get_reader(name):
    return _entry(name).fn


def searches(name):
    """True if the source runs searches itself (see module docstring)."""
    return _entry(name).searches


def reader_names():
    return sorted(_READERS)


def parse_config(detail):
    """`source_detail` -> config: JSON objects are decoded, anything else stays a string."""
    detail = (detail or "").strip()
    return json.loads(detail) if detail.startswith("{") else detail


def read(source, detail, query, company="", seen=frozenset()):
    """Run the reader for one company. This is the entry point the app and tools use."""
    entry = _entry(source)
    if entry.accepts_seen:
        return entry.fn(parse_config(detail), query, company, seen=seen)
    return entry.fn(parse_config(detail), query, company)


def read_titles(source, detail, titles, company="", seen=frozenset()):
    """Jobs matching any of `titles`, fetching as the source needs: once per title for sites
    that search, once in all for sites that return every job. Duplicates are removed."""
    entry = _entry(source)
    cfg = parse_config(detail)
    extra = {"seen": seen} if entry.accepts_seen else {}
    if entry.all_titles:
        batches = [entry.fn(cfg, list(titles), company, **extra)]
    elif entry.searches:
        batches = [entry.fn(cfg, t, company, **extra) for t in (titles or [""])]
    else:
        batches = [entry.fn(cfg, "", company, **extra)]
    out, ids = [], set()
    for job in (j for batch in batches for j in batch):
        if job.job_id not in ids:
            ids.add(job.job_id)
            out.append(job)
    return out
