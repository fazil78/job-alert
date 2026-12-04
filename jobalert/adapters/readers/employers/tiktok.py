"""TikTok (lifeattiktok.com).

Source: POST https://api.lifeattiktok.com/api/v1/public/supplier/search/job/posts
"""
import time

from .. import limits
from ..registry import reader
from ... import http
from ....domain import Job
from ....domain.timeutil import date_from_timestamp


def search(query, location=""):
    jobs, offset = [], 0
    for _ in range(limits.MAX_PAGES):
        body = {"keyword": query, "limit": 50, "offset": offset, "job_category_id_list": [], "location_code_list": [],
                "subject_id_list": [], "recruitment_id_list": [], "portal_type": 4, "job_function_id_list": [],
                "portal_entrance": 1}
        d = http.get("https://api.lifeattiktok.com/api/v1/public/supplier/search/job/posts", method="POST", json=body,
                 headers={"website-path": "tiktok"}).json().get("data") or {}
        rows = d.get("job_post_list") or []
        for j in rows:
            city = (j.get("city_info") or {})
            jobs.append(Job("TikTok", str(j["id"]), j.get("title", ""), f"https://lifeattiktok.com/search/{j['id']}",
                            [city.get("en_name") or city.get("name") or ""],
                            date_from_timestamp(int(j["publish_time"]) // 1000) if j.get("publish_time") else "",
                            (j.get("description") or "") + "\n" + (j.get("requirement") or ""), j.get("code", "")))
        offset += len(rows)
        if not rows or offset >= (d.get("count") or 0):
            break
        time.sleep(limits.PAUSE)
    return jobs


@reader("employer:tiktok")
def read(config, query, company=""):
    return search(query)
