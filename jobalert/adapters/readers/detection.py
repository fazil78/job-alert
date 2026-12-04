"""Recognise a job board from a URL: which reader can read it, and with what config.

Used by the weekly quiet-company check (finding where a company moved) and by the
maintainer's platform scan. Each pattern maps a link or request URL to (source, config);
config is a string slug or a dict, as the reader expects.
"""
import re
from urllib.parse import parse_qs, unquote, urlparse

_SKIP = {"embed", "js", "job_board", "jobs", "careers", "apply", "en", "en-us", "en-US", "api", "v1", "widget",
         "accounts", "assets", "static", "cdn", "www", "app", "__assets__", "internal"}


def candidates(url):
    """Possible (source, config) pairs for a URL; [] if it isn't a known job board."""
    u = urlparse(url)
    host, path, q = u.netloc.lower(), [p for p in u.path.split("/") if p], parse_qs(u.query)
    first = next((p for p in path if p not in _SKIP), "")
    sub = host.split(".")[0]
    out = []
    if "greenhouse.io" in host:
        out += [("greenhouse", q["for"][0])] if q.get("for") else []
        out += [("greenhouse", first)] if first else []
    elif host == "jobs.lever.co" and first:
        out.append(("lever", first))
    elif "ashbyhq.com" in host and first:
        out.append(("ashby", unquote(first)))
    elif "smartrecruiters.com" in host and first and sub in ("jobs", "careers"):
        out.append(("smartrecruiters", first))
    elif "myworkdayjobs.com" in host:
        m = re.match(r"([^.]+)\.(wd\d+)\.myworkdayjobs\.com", host)
        site = next((p for p in path if not re.match(r"^[a-z]{2}-[A-Z]{2}$", p) and p not in ("wday", "cxs", "job")), "")
        if m and site and site != m.group(1):
            out.append(("workday", f"{m.group(1)}/{m.group(2)}/{site}"))
    elif "workable.com" in host:
        if "accounts" in path and path.index("accounts") + 1 < len(path):
            out.append(("workable", {"slug": path[path.index("accounts") + 1]}))
        elif first and first != "j":
            out.append(("workable", {"slug": first}))
    elif "rippling.com" in host and first:
        out.append(("rippling", {"slug": first}))
    elif host.endswith(".bamboohr.com"):
        out.append(("bamboohr", {"slug": sub}))
    elif host.endswith(".breezy.hr"):
        out.append(("breezy", {"slug": sub}))
    elif host == "jobs.jobvite.com" and first:
        out.append(("jobvite", {"slug": first}))
    elif host.endswith(".icims.com") and not host.startswith("internal-"):
        out.append(("icims", {"slug": sub}))
    elif "ultipro.com" in host:
        m = re.search(r"/([A-Z0-9]+)/JobBoard/([0-9a-f-]{36})", u.path, re.I)
        if m:
            out.append(("ukg", {"host": host, "tenant": m.group(1), "board": m.group(2)}))
    elif "workforcenow.adp.com" in host and q.get("cid"):
        out.append(("adp", {"cid": q["cid"][0]}))
    elif "m-cloud.io" in host and q.get("companyName"):
        out.append(("mcloud", {"company_id": q["companyName"][0].split("/")[-1]}))
    elif host == "jobs.gem.com" and first:
        out.append(("gem", {"slug": first}))
    elif host.endswith(".applytojob.com"):
        out.append(("jazzhr", {"slug": sub}))
    elif "paylocity.com" in host:
        m = re.search(r"/jobs/(?:All|Details)/([0-9a-f-]{36})", u.path, re.I)
        if m:
            out.append(("paylocity", {"guid": m.group(1)}))
    elif "avature" in host or "/careers/SearchJobs" in u.path or "/careers/JobDetail" in u.path:
        m = re.match(r"(.*?/careers)(/|$)", u.path, re.I)
        if m:
            out.append(("avature", {"base": f"https://{host}{m.group(1)}"}))
    return out
