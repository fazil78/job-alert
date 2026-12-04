"""ADP Workforce Now career centers.

Config: {"cid": "<guid>"}
Source: https://workforcenow.adp.com/mascsr/default/careercenter/public/events/staffing/v1/job-requisitions
"""
from ..registry import reader
from ..text import any_word_in
from ... import http
from ....domain import Job


@reader("adp", searches=False)
def read(cfg, query, company=""):
    d = http.get("https://workforcenow.adp.com/mascsr/default/careercenter/public/events/staffing/v1/job-requisitions",
             params={"cid": cfg["cid"], "ccId": cfg.get("ccId", "19000101_000001"), "lang": "en_US",
                     "locale": "en_US", "$top": "100"}).json()
    out = []
    for j in d.get("jobRequisitions") or []:
        title = j.get("requisitionTitle", "")
        if not any_word_in(title, query):
            continue
        jid = str(j.get("itemID", ""))
        locs = [(l.get("nameCode") or {}).get("shortName", "") for l in j.get("requisitionLocations") or []]
        out.append(Job(company, jid, title, "https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html"
                       f"?cid={cfg['cid']}&jobId={jid}", locs, (j.get("postDate") or "")[:10], "", jid))
    return out
