"""The only HTTP transport the application uses.

Order per request: guard (allow-list) -> credentials -> network -> audit.
A refused request never reaches the inner transport.
"""

from __future__ import annotations

import logging
import time

import httpx

from cftui.api.allowlist import Guard, ReadOnlyViolation
from cftui.api.audit import AuditLog
from cftui.token import Secret

log = logging.getLogger("cftui.http")

USER_AGENT = "cftui/0.1 (read-only)"


class ReadOnlyTransport(httpx.AsyncBaseTransport):
    def __init__(
        self,
        guard: Guard,
        audit: AuditLog,
        secret: Secret,
        inner: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._guard = guard
        self._audit = audit
        self._secret = secret
        self._inner = inner or httpx.AsyncHTTPTransport(http2=False, retries=0)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        try:
            decision = self._guard.check(request.method, request.url)
        except ReadOnlyViolation as exc:
            self._audit.add(exc.method, exc.label, "blocked", reason=exc.reason)
            log.warning("blocked %s %s: %s", exc.method, exc.label, exc.reason)
            raise

        request.headers.pop("Authorization", None)
        request.headers.pop("Cookie", None)
        if decision.send_auth:
            request.headers["Authorization"] = self._secret.reveal()
        request.headers["User-Agent"] = USER_AGENT

        started = time.monotonic()
        try:
            response = await self._inner.handle_async_request(request)
        except httpx.HTTPError as exc:
            elapsed = int((time.monotonic() - started) * 1000)
            self._audit.add(
                request.method, decision.label, "error", None, elapsed, type(exc).__name__
            )
            log.info("error %s %s: %s", request.method, decision.label, type(exc).__name__)
            raise
        elapsed = int((time.monotonic() - started) * 1000)
        self._audit.add(request.method, decision.label, "sent", response.status_code, elapsed)
        log.info(
            "%s %s -> %s (%sms)", request.method, decision.label, response.status_code, elapsed
        )
        return response

    async def aclose(self) -> None:
        await self._inner.aclose()
