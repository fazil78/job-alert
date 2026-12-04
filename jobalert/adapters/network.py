"""The internet check (FR12): before fetching, make sure the internet is reachable."""
from . import http

CHECK_URLS = ("https://www.gstatic.com/generate_204", "https://cloudflare.com", "https://github.com")


class InternetCheck:
    def online(self):
        return any(http.reachable(u) for u in CHECK_URLS)
