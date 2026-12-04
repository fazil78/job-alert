"""Small text helpers readers share."""
import re
from html import unescape


def all_words_in(title, query):
    """Every word of the search phrase is in the title (an empty phrase matches everything).
    Used to keep results relevant and to stop paging once results drift off-topic."""
    t = (title or "").lower()
    return all(w in t for w in (query or "").lower().split())


def any_word_in(title, query):
    """At least one word of the search phrase is in the title (an empty phrase matches everything).
    Used by readers whose site has no search, to narrow the full job list."""
    t = (title or "").lower()
    return not query or any(w in t for w in query.lower().split())


def strip_html(html):
    """HTML -> plain text on one line."""
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", unescape(html or "")))).strip()
