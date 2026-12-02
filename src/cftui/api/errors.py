"""API errors with user-facing messages. Messages never include secrets."""

from __future__ import annotations

from http import HTTPStatus

RETRYABLE_STATUS = frozenset({502, 503, 504, 520, 530})


class ApiError(Exception):
    def __init__(self, kind: str, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.status = status

    @property
    def reason(self) -> str:
        return self.message


def status_phrase(status: int) -> str:
    try:
        return f"{status} {HTTPStatus(status).phrase}"
    except ValueError:
        return f"{status} Unknown Status"


def error_for_status(status: int) -> ApiError:
    if status == 401:
        return ApiError("unauthorized", "API key invalid or revoked", status)
    if status == 403:
        return ApiError(
            "forbidden", "Forbidden: missing permission or key restricted by rate limiting", status
        )
    if status == 404:
        return ApiError("not_found", "Not found", status)
    if status == 429:
        return ApiError("throttled", "429 Too Many Requests (throttled)", status)
    if status in RETRYABLE_STATUS or status >= 500:
        return ApiError("server", status_phrase(status), status)
    return ApiError("http", status_phrase(status), status)
