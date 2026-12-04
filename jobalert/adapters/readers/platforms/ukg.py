"""UKG (UltiPro) recruiting boards.

Config: {"tenant": "ACM1000ACME", "board": "<guid>", "host": "recruiting.ultipro.com"}
Source: https://{host}/{tenant}/JobBoard/{board}/JobBoardView/LoadSearchResults
"""
import time

from .. import limits
from ..registry import reader
from ... import http
from ....domain import Job


@reader("ukg")
def read(cfg, query, company=""):
    base = f"https://{cfg.get('host', 'recruiting.ultipro.com')}/{cfg['tenant']}/JobBoard/{cfg['board']}"
    jobs, skip = [], 0
    for _ in range(limits.MAX_PAGES):
        d = http.get(f"{base}/JobBoardView/LoadSearchResults", method="POST", json={"opportunitySearch": {
            "Top": 50, "Skip": skip, "QueryString": query, "Filters": [],
            "OrderBy": [{"Value": "postedDateDesc", "PropertyName": "PostedDate", "Ascending": False}]}}).json()
        rows = d.get("opportunities") or []
        for o in rows:
            locs = [", ".join(x for x in ((l.get("Address") or {}).get("City"),
                                          ((l.get("Address") or {}).get("State") or {}).get("Code")) if x)
                    for l in o.get("Locations") or []]
            jobs.append(Job(company, o["Id"], o.get("Title", ""), f"{base}/OpportunityDetail?opportunityId={o['Id']}",
                            locs, (o.get("PostedDate") or "")[:10], o.get("BriefDescription") or "",
                            o.get("RequisitionNumber") or ""))
        skip += len(rows)
        if not rows or skip >= (d.get("totalCount") or 0):
            break
        time.sleep(limits.PAUSE)
    return jobs
