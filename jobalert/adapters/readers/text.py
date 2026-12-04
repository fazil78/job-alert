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


_BLOCK_END = re.compile(r"(?i)<br\b[^>]*>|</(?:p|div|li|ul|ol|h[1-6]|tr|section)>")


_TAG = re.compile(r"(?i)</?(?:p|div|span|br|ul|ol|li|b|i|u|em|strong|h[1-6]|a|table|tr|td|section|font)(?:\s[^<>]*)?/?>")


def plain(text):
    """A description some site sent with HTML in it, as plain text. Other text is left alone."""
    return description_text(text) if _TAG.search(text or "") else text


def strip_html(html):
    """HTML -> plain text on one line."""
    return " ".join(description_text(html).split())


def description_text(html):
    """HTML -> plain text, with a line break after each paragraph, heading and list item."""
    text = re.sub(r"\s+", " ", unescape(html or ""))
    text = unescape(re.sub(r"<[^>]+>", " ", _BLOCK_END.sub("\n", text)))
    return "\n".join(line for line in (" ".join(x.split()) for x in text.split("\n")) if line)
