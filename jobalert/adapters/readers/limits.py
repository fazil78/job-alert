"""
Politeness limits shared by all readers (NFR3).

Readers read these at call time (limits.MAX_PAGES), so a tool can lower them in one place,
for example the maintainer's check reads only one page per company.
"""
US_ONLY = True          # ask sites that can search by country for US jobs only (the filters still check)
MAX_PAGES = 10          # safety cap on result pages per search
PAUSE = 0.5             # seconds between result pages
PAGE_FETCH_PAUSE = 0.3  # seconds between job pages (sitemap reader)
MAX_PAGE_FETCH = 150    # most new job pages the sitemap reader opens per run
