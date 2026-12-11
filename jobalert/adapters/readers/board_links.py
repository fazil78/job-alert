"""A company's public jobs page, worked out from the job board Job Alert reads.

Used for the company's link on the Companies page when the list has no careers address for it
(about a third of companies). Unknown boards give "", and the page falls back to the website.
"""
import json
from urllib.parse import urlparse


def _detail(detail):
    try:
        d = json.loads(detail)
        return d if isinstance(d, dict) else {}
    except (TypeError, ValueError):
        return {}


def _slug(detail):
    return (detail or "").strip() if detail and not detail.strip().startswith("{") else _detail(detail).get("slug", "")


def board_page(source, detail):
    """The public page listing the company's jobs on its board, or ""."""
    d = _detail(detail)
    slug = _slug(detail)
    if source == "workday" and slug.count("/") == 2:
        tenant, wd, site = slug.split("/")
        return f"https://{tenant}.{wd}.myworkdayjobs.com/{site}"
    if source == "greenhouse" and slug:
        return f"https://job-boards.greenhouse.io/{slug}"
    if source == "lever" and slug:
        return f"https://jobs.lever.co/{slug}"
    if source == "ashby" and slug:
        return f"https://jobs.ashbyhq.com/{slug}"
    if source == "smartrecruiters" and slug:
        return f"https://jobs.smartrecruiters.com/{slug}"
    if source == "rippling" and slug:
        return f"https://ats.rippling.com/{slug}/jobs"
    if source == "oracle" and d.get("host") and d.get("site"):
        return f"https://{d['host']}/hcmUI/CandidateExperience/en/sites/{d['site']}/requisitions"
    if source == "ukg" and d.get("host") and d.get("tenant") and d.get("board"):
        return f"https://{d['host']}/{d['tenant']}/JobBoard/{d['board']}/"
    if source == "eightfold" and d.get("host"):
        return f"https://{d['host']}/careers"
    if source in ("radancy", "jibe") and d.get("host"):
        return f"https://{d['host']}/"
    if source in ("phenom", "avature", "paradox", "rmk") and d.get("base"):
        return d["base"]
    if source == "page" and d.get("url"):
        return d["url"]
    if source == "sitemap" and d.get("sitemaps"):
        u = urlparse(d["sitemaps"][0])
        return f"{u.scheme}://{u.netloc}/" if u.netloc else ""
    return ""
