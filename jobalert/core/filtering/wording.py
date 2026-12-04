"""Word matching shared by the title and experience rules."""
import re


def normalize(text):
    """Lower-case words only: "UX/UI Designer" and "UX / UI Designer" both become "ux ui designer"."""
    return " ".join(re.sub(r"[^a-z0-9+#]+", " ", (text or "").lower()).split())


def has_phrase(text, phrase):
    """The phrase's words appear next to each other in the text, as whole words."""
    return re.search(r"\b" + re.escape(normalize(phrase)) + r"\b", normalize(text)) is not None


def has_word_start(text, word):
    """Like has_phrase, but also catches longer forms: "intern" matches "Internship"."""
    return re.search(rf"(?<![a-z0-9]){re.escape(word.lower())}", (text or "").lower()) is not None
