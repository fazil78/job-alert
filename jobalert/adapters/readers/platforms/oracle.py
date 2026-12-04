"""Oracle Cloud HCM career sites.

Config: {"host": "xxxx.fa.us2.oraclecloud.com", "site": "CX_1"}
Source: https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions
An empty keyword returns nothing, so the app always searches with a phrase.
"""
import time

from .. import limits
from ..details import details
from ..registry import reader
from ..text import description_text
from ..us_search import is_us, us_only
from ... import http
from ....domain import Job


@reader("oracle")
def read(cfg, query, company=""):
    host, site = cfg["host"], cfg["site"]

    def find_us(q):
        finder = f'findReqs;siteNumber={site},facetsList=LOCATIONS,keyword="{q}",limit=1'
        d = http.get(f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions",
                     params={"onlyData": "true", "expand": "locationsFacet", "finder": finder}).json()
        facet = ((d.get("items") or [{}])[0]).get("locationsFacet") or []
        return next((str(x["Id"]) for x in facet if is_us(x.get("Name"))), None)
    return us_only(("oracle", host, site), query, find_us, lambda us: _search(cfg, query, company, us))


def _search(cfg, query, company, us):
    host, site = cfg["host"], cfg["site"]
    jobs, offset, limit = [], 0, 25
    for _ in range(limits.MAX_PAGES):
        kw = f'keyword="{query}",' if query else ""   # an empty keyword returns nothing
        place = f"selectedLocationsFacet={us}," if us else ""
        finder = f'findReqs;siteNumber={site},{kw}{place}limit={limit},offset={offset},sortBy=POSTING_DATES_DESC'
        d = http.get(f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions",
                 params={"onlyData": "true", "expand": "requisitionList.secondaryLocations", "finder": finder}).json()
        items = d.get("items") or [{}]
        reqs = items[0].get("requisitionList") or []
        for j in reqs:
            locs = [j.get("PrimaryLocation", "")] + [x.get("Name", "") for x in j.get("secondaryLocations") or []]
            jobs.append(Job(company, str(j["Id"]), j.get("Title", ""),
                            f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{j['Id']}",
                            [x for x in locs if x], (j.get("PostedDate") or "")[:10],
                            j.get("ShortDescriptionStr") or "", str(j["Id"])))
        offset += len(reqs)
        if not reqs or offset >= (items[0].get("TotalJobsCount") or 0):
            break
        time.sleep(limits.PAUSE)
    return jobs


@details("oracle")
def fetch_details(cfg, job):
    finder = f'ById;Id="{job.job_id}",siteNumber={cfg["site"]}'
    d = http.get(f"https://{cfg['host']}/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails",
                 params={"onlyData": "true", "expand": "all", "finder": finder}).json()
    item = (d.get("items") or [{}])[0]
    return "\n".join(description_text(item.get(k)) for k in
                     ("ExternalDescriptionStr", "ExternalResponsibilitiesStr", "ExternalQualificationsStr"))
