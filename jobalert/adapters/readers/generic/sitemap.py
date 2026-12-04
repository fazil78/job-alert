"""Custom career sites that list their job pages in a sitemap.

Config: {"sitemaps": [url, ...], "pattern": regex matching job page URLs}
        (found by maintainer/sitemap_config.py)

Job pages are read for schema.org JobPosting data, falling back to the page's
og:title / <h1> / <title>. To stay light:
- pages already seen (passed in by the engine) are never fetched again;
- the reader gets all of the user's titles at once; when job URLs contain words, only URLs
  containing every word of a title are fetched (bare-id URLs can't be narrowed);
- only the newest limits.MAX_PAGE_FETCH entries are considered, so after the first run only
  genuinely new jobs are opened (big sites have thousands of old jobs in their sitemaps);
- jobs already seen that are still listed are returned without a title (not re-read), so the
  run knows they're still open.
"""
import re
import time
from html import unescape

from .. import jsonld, limits
from ..registry import reader
from ... import http
from ....domain import Job

_GENERIC_URL_WORDS = {"job", "jobs", "career", "careers", "en", "us"}


def sitemap_entries(urls, depth=0):
    """(url, lastmod) pairs from sitemaps, following sitemap indexes (2 levels at most)."""
    out = []
    for sm in urls:
        txt = http.get_text(sm)
        pairs = []
        for block in re.findall(r"<(?:url|sitemap)>(.*?)</(?:url|sitemap)>", txt, re.S):
            loc = re.search(r"<loc>\s*([^<\s]+)\s*</loc>", block)
            mod = re.search(r"<lastmod>\s*([^<\s]+)\s*</lastmod>", block)
            if loc:
                pairs.append((unescape(loc.group(1)), mod.group(1) if mod else ""))
        if "<sitemapindex" in txt and depth < 2:
            out += sitemap_entries([u for u, _ in pairs], depth + 1)
        else:
            out += pairs
    return out


def read_job_page(url):
    """(title, locations, date posted, description) from one job page."""
    html = http.get_text(url)
    postings = jsonld.job_postings(html)
    if postings:
        p = postings[0]
        return jsonld.title(p), jsonld.locations(p), jsonld.date_posted(p), jsonld.description(p)
    for pat in (r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"', r"<h1[^>]*>(.*?)</h1>", r"<title>(.*?)</title>"):
        m = re.search(pat, html, re.S | re.I)
        if m:
            title = unescape(re.sub("<[^>]+>", "", m.group(1))).strip()
            if title:
                return title, [], "", ""
    return "", [], "", ""


def _url_words(url):
    return set(re.findall(r"[a-z]{3,}", re.sub(r"https?://[^/]+", "", url).lower()))


def _wanted(entries, titles):
    """Job URLs worth considering. When the URLs carry words, only those containing every word
    of at least one title, side by side; when they're bare ids, there's nothing to narrow on."""
    wanted = [f" {_plain(t)} " for t in titles if t.strip()]
    has_words = sum(1 for u, _ in entries[:50] if len(_url_words(u) - _GENERIC_URL_WORDS) >= 2) > 25
    return [u for u, _ in entries
            if not (has_words and wanted and not any(w in f" {_plain(re.sub(r'https?://[^/]+', '', u))} " for w in wanted))]


def _plain(text):
    """Letters and digits only, so "ux/ui designer" is found in ".../lead-ux-ui-designer/"."""
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def _job_id(url):
    ids = re.findall(r"\d{3,}", url)
    return ids[-1] if ids else url


@reader("sitemap", accepts_seen=True, all_titles=True)
def read(cfg, titles, company="", seen=frozenset()):
    """titles: a list of search phrases, or one phrase."""
    titles = [titles] if isinstance(titles, str) else titles
    pat = re.compile(cfg["pattern"])
    entries = sorted(((u, m) for u, m in sitemap_entries(cfg["sitemaps"]) if pat.search(u)),
                     key=lambda x: x[1], reverse=True)     # newest first
    newest = _wanted(entries, titles)[:limits.MAX_PAGE_FETCH]
    # still listed and already read: report as open without re-reading (title "" = unchanged)
    jobs = [Job(company, _job_id(u), "", u) for u in newest if u in seen]
    for url in (u for u in newest if u not in seen):
        try:
            title, locs, posted, desc = read_job_page(url)
        except http.RequestError:
            continue
        if title:
            jobs.append(Job(company, _job_id(url), title, url, locs, posted, desc, _job_id(url)))
        time.sleep(limits.PAGE_FETCH_PAUSE)
    return jobs
