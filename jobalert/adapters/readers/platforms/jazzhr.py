"""JazzHR job boards (applytojob.com).

Config: {"slug": "acme"}
Source: https://{slug}.applytojob.com/apply (HTML)
"""
import re
from html import unescape

from ..registry import reader
from ..text import any_word_in
from ... import http
from ....domain import Job


@reader("jazzhr", searches=False)
def read(cfg, query, company=""):
    r = http.get(f"https://{cfg['slug']}.applytojob.com/apply")
    rows = re.findall(r'href="(https://[^"]+\.applytojob\.com/apply/([A-Za-z0-9]+)/[^"]*)"[^>]*>\s*([^<]{2,200})', r.text)
    seen, out = set(), []
    for url, jid, title in rows:
        if jid not in seen and any_word_in(title, query):
            seen.add(jid)
            out.append(Job(company, jid, unescape(title).strip(), url, [], "", "", jid))
    return out
