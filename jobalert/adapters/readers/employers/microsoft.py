"""Microsoft careers (an Eightfold site).

Source: https://apply.careers.microsoft.com/api/pcsx/search
Microsoft rate-limits fast paging, so pages are 2 seconds apart.
"""
from ..registry import reader
from ..platforms.eightfold import search_pcsx


def search(query, location="United States"):
    return search_pcsx("apply.careers.microsoft.com", "microsoft.com", query, "Microsoft", location, pause=2) or []


@reader("employer:microsoft")
def read(config, query, company=""):
    return search(query)
