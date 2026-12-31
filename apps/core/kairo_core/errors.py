"""Errors that modules raise and the HTTP layer translates."""


class KairoError(Exception):
    """An expected failure whose message is safe to show to the caller."""

    status_code = 400


class InvalidRequestError(KairoError):
    status_code = 400


class UnauthorizedError(KairoError):
    status_code = 401


class ForbiddenError(KairoError):
    status_code = 403


class NotFoundError(KairoError):
    status_code = 404


class ConflictError(KairoError):
    status_code = 409


class TooLargeError(KairoError):
    status_code = 413


class UnavailableError(KairoError):
    status_code = 503


class TooManyRequestsError(KairoError):
    status_code = 429
