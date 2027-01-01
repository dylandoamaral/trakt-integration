"""Exceptions raised by the Trakt client."""


class TraktException(Exception):
    """The trakt Exception class."""


class TraktRateLimitException(TraktException):
    """Raised when Trakt asks to wait too long before the next request."""
