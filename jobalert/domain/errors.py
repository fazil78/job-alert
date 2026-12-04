"""Errors that cross layer boundaries."""


class RateLimited(Exception):
    """A job site kept answering "too many requests": skip it until the next run (FR3 Q3.2).
    Not a failure: it never counts toward a company being broken."""


class TokenRejected(Exception):
    """GitHub refused the token: it expired or was revoked."""
