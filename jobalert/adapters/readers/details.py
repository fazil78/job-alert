"""Full job descriptions for new jobs (FR3 Q3.2: descriptions are fetched only for newly seen jobs).

Job lists are fetched without descriptions wherever the site allows (they're most of the
download), so a reader can register a details fetcher for its source:

    @details("greenhouse")
    def fetch(config, job) -> str        config: the company's reader config (e.g. the board slug)

Sources without one fall back to the job page: its schema.org JobPosting description if it
has one, else the page's main text (scripts, styles, navigation, headers and footers removed).
That text is noisier, but it's enough for the experience and sponsorship rules to read.
"""
import re
from html import unescape

from . import jsonld
from .registry import parse_config
from .. import http

MAX_PAGE_TEXT = 20000
_NOISE = re.compile(r"<(script|style|noscript|nav|header|footer|svg|form)\b.*?</\1>", re.S | re.I)

_DETAILS = {}


def details(name):
    def register(fn):
        _DETAILS[name] = fn
        return fn
    return register


def page_text(html):
    """Readable main text of a page."""
    body = _NOISE.sub(" ", html)
    body = re.sub(r"<(br|p|li|div|h\d)\b[^>]*>", "\n", body, flags=re.I)
    text = unescape(re.sub(r"<[^>]+>", " ", body))
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())[:MAX_PAGE_TEXT]


def from_job_page(config, job):
    """The job page's JSON-LD description, else its main text."""
    html = http.get_text(job.url)
    postings = jsonld.job_postings(html)
    return jsonld.description(postings[0]) if postings else page_text(html)


def fetch_description(source, detail, job):
    """Full description for one job: the source's own fetcher, else the job page."""
    return _DETAILS.get(source, from_job_page)(parse_config(detail), job)
