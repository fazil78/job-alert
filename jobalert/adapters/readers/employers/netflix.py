"""Netflix jobs (an Eightfold site, older interface).

Source: https://explore.jobs.netflix.net/api/apply/v2/jobs
"""
from ..registry import reader
from ..platforms.eightfold import search_apply_v2


def search(query, location=""):
    return search_apply_v2("explore.jobs.netflix.net", "netflix.com", query, "Netflix", location)


@reader("employer:netflix")
def read(config, query, company=""):
    return search(query)
