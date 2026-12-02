"""Read-only Codefresh Classic client. Every method is a GET through ReadOnlyTransport."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from typing import Any
from urllib.parse import quote

import httpx

from cftui.api.allowlist import API_BASE, Guard
from cftui.api.audit import AuditLog
from cftui.api.errors import RETRYABLE_STATUS, ApiError, error_for_status
from cftui.api.models import Build, Identity, Pipeline, Project, parse_steps
from cftui.api.transport import ReadOnlyTransport
from cftui.token import Secret

log = logging.getLogger("cftui.client")

MAX_ATTEMPTS = 3
BACKOFF_BASE_S = 1.0
RETRY_AFTER_CAP_S = 30.0
TIMEOUT_S = 15.0
PAGE_SIZE = 100

Sleep = Callable[[float], Awaitable[None]]
ThrottleListener = Callable[[bool], None]


def make_http_client(
    secret: Secret,
    audit: AuditLog,
    guard: Guard,
    inner: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient:
    """The single factory for HTTP clients. Nothing else may build an httpx client."""
    return httpx.AsyncClient(
        transport=ReadOnlyTransport(guard, audit, secret, inner),
        timeout=httpx.Timeout(TIMEOUT_S),
        follow_redirects=False,
        trust_env=False,
    )


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("Retry-After")
    if value is None:
        return None
    try:
        return min(max(float(value), 0.0), RETRY_AFTER_CAP_S)
    except ValueError:
        return None


class CodefreshClient:
    def __init__(
        self,
        http: httpx.AsyncClient,
        guard: Guard,
        *,
        sleep: Sleep = asyncio.sleep,
        on_throttle: ThrottleListener | None = None,
    ) -> None:
        self._http = http
        self._guard = guard
        self._sleep = sleep
        self._on_throttle = on_throttle or (lambda _active: None)
        self._semaphore = asyncio.Semaphore(4)

    @property
    def guard(self) -> Guard:
        return self._guard

    async def aclose(self) -> None:
        await self._http.aclose()

    # -- core ---------------------------------------------------------------
    async def _write(self, method: str, url: str, body: Any | None = None) -> Any:
        """Send one write. Never retried: a failed write is reported, not repeated."""
        async with self._semaphore:
            try:
                response = await self._http.request(method, url, json=body)
            except httpx.TimeoutException as exc:
                raise ApiError("timeout", "timeout: the change may or may not be applied") from exc
            except httpx.TransportError as exc:
                raise ApiError("network", f"network error: {type(exc).__name__}") from exc
        if response.status_code < 400:
            try:
                return response.json() if response.content else None
            except ValueError:
                return None
        if response.status_code == 409:
            raise ApiError(
                "conflict",
                "the pipeline changed elsewhere; press r to reload and try again",
                409,
            )
        error = error_for_status(response.status_code)
        detail = _message(response)
        if detail and response.status_code in (400, 422):
            error = ApiError(error.kind, f"{error.message}: {detail}", response.status_code)
        raise error

    async def _get_json(self, url: str, params: Mapping[str, Any] | None = None) -> Any:
        clean = {k: v for k, v in (params or {}).items() if v not in (None, "")}
        async with self._semaphore:
            for attempt in range(1, MAX_ATTEMPTS + 1):
                try:
                    # params=None, not {}: an empty mapping makes httpx drop the URL's
                    # own query string, which breaks signed log URLs.
                    response = await self._http.get(url, params=clean or None)
                except httpx.TimeoutException as exc:
                    if attempt == MAX_ATTEMPTS:
                        raise ApiError("timeout", f"timeout after {TIMEOUT_S:.0f}s") from exc
                    await self._sleep(BACKOFF_BASE_S * 2 ** (attempt - 1))
                    continue
                except httpx.TransportError as exc:
                    if attempt == MAX_ATTEMPTS:
                        raise ApiError("network", f"network error: {type(exc).__name__}") from exc
                    await self._sleep(BACKOFF_BASE_S * 2 ** (attempt - 1))
                    continue

                status = response.status_code
                if status < 400:
                    self._on_throttle(False)
                    try:
                        return response.json()
                    except ValueError as exc:
                        raise ApiError("decode", "response is not valid JSON", status) from exc
                if status == 429 and attempt < MAX_ATTEMPTS:
                    self._on_throttle(True)
                    wait = _retry_after(response)
                    await self._sleep(wait if wait is not None else BACKOFF_BASE_S * 2**attempt)
                    continue
                if status in RETRYABLE_STATUS and attempt < MAX_ATTEMPTS:
                    await self._sleep(BACKOFF_BASE_S * 2 ** (attempt - 1))
                    continue
                self._on_throttle(False)
                raise error_for_status(status)
        raise ApiError("internal", "retry loop exhausted")  # pragma: no cover

    # -- endpoints ----------------------------------------------------------
    async def whoami(self) -> Identity:
        return Identity.parse(await self._get_json(f"{API_BASE}/user"))

    async def key_scopes(self, key_id: str) -> list[str] | None:
        try:
            data = await self._get_json(f"{API_BASE}/auth/key/{key_id}")
        except ApiError:
            return None
        scopes = data.get("scopes") if isinstance(data, Mapping) else None
        return [str(s) for s in scopes] if isinstance(scopes, list) else None

    async def list_projects(self) -> list[Project]:
        items: list[Project] = []
        offset = 0
        while True:
            data = await self._get_json(
                f"{API_BASE}/projects", {"limit": PAGE_SIZE, "offset": offset}
            )
            raw = data if isinstance(data, list) else (data or {}).get("projects", [])
            items.extend(Project.parse(p) for p in raw)
            if len(raw) < PAGE_SIZE:
                return items
            offset += PAGE_SIZE

    async def list_pipelines(self) -> list[Pipeline]:
        items: list[Pipeline] = []
        offset = 0
        while True:
            data = await self._get_json(
                f"{API_BASE}/pipelines", {"limit": PAGE_SIZE, "offset": offset}
            )
            raw = data if isinstance(data, list) else (data or {}).get("docs", [])
            items.extend(Pipeline.parse(p) for p in raw)
            if len(raw) < PAGE_SIZE:
                return items
            offset += PAGE_SIZE

    async def list_builds(
        self,
        *,
        page: int = 1,
        limit: int = 25,
        status: str | None = None,
        pipeline_id: str | None = None,
        branch: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[Build]:
        data = await self._get_json(
            f"{API_BASE}/workflow",
            {
                "limit": limit,
                "page": page,
                "status": status,
                "pipeline": pipeline_id,
                "branchName": branch,
                "startDate": start_date,
                "endDate": end_date,
            },
        )
        container = data.get("workflows", data) if isinstance(data, Mapping) else {}
        raw = container.get("docs", []) if isinstance(container, Mapping) else []
        return [Build.parse(b) for b in raw]

    async def count_builds(self, pipeline_id: str) -> int | None:
        """All-time build count of a pipeline: one request with limit=1, read `total`."""
        data = await self._get_json(
            f"{API_BASE}/workflow", {"limit": 1, "page": 1, "pipeline": pipeline_id}
        )
        container = data.get("workflows", data) if isinstance(data, Mapping) else {}
        total = container.get("total") if isinstance(container, Mapping) else None
        return (
            int(total) if isinstance(total, int | float) and not isinstance(total, bool) else None
        )

    # -- V2: pipeline, project, triggers ------------------------------------
    async def get_pipeline(self, name: str) -> Mapping[str, Any]:
        """Full pipeline object (metadata + spec). Encrypted values come back as *****."""
        data = await self._get_json(f"{API_BASE}/pipelines/{pipeline_path(name)}")
        return data if isinstance(data, Mapping) else {}

    async def replace_pipeline(self, name: str, pipeline: Mapping[str, Any]) -> Any:
        return await self._write("PUT", f"{API_BASE}/pipelines/{pipeline_path(name)}", pipeline)

    async def get_project(self, project_id: str) -> Mapping[str, Any]:
        data = await self._get_json(f"{API_BASE}/projects/{project_id}")
        return data if isinstance(data, Mapping) else {}

    async def patch_project_variables(self, project_id: str, variables: list[Any]) -> Any:
        return await self._write(
            "PATCH", f"{API_BASE}/projects/{project_id}", {"variables": variables}
        )

    async def event_triggers(self, pipeline_id: str) -> list[Mapping[str, Any]]:
        data = await self._get_json(f"{API_BASE}/hermes/triggers/pipeline/{pipeline_id}")
        return [t for t in data if isinstance(t, Mapping)] if isinstance(data, list) else []

    async def delete_event_trigger(self, event: str, pipeline_id: str) -> Any:
        url = f"{API_BASE}/hermes/triggers/{quote(event, safe='')}/{pipeline_id}"
        return await self._write("DELETE", url)

    async def get_build(self, build_id: str) -> Build:
        return Build.parse(await self._get_json(f"{API_BASE}/builds/{build_id}"))

    async def get_steps(self, build_id: str) -> list[Any]:
        data = await self._get_json(f"{API_BASE}/workflow/{build_id}/context-revision")
        return parse_steps(data)

    async def get_progress(self, progress_id: str) -> Mapping[str, Any]:
        data = await self._get_json(f"{API_BASE}/progress/{progress_id}")
        return data if isinstance(data, Mapping) else {}

    async def get_finished_log(self, progress_id: str) -> Mapping[str, Any]:
        """Full log JSON of a finished build: {steps:[{name, logs[], status, ...}]}."""
        progress = await self.get_progress(progress_id)
        location = progress.get("location") or {}
        url = location.get("url") if isinstance(location, Mapping) else None
        if not url:
            raise ApiError("no_log", "log is not available for this build")
        self._guard.permit_signed_url(str(url))
        data = await self._get_json(str(url))
        return data if isinstance(data, Mapping) else {}


def pipeline_path(name: str) -> str:
    """URL path segment for a pipeline name: "project/pipeline" -> "project%2Fpipeline"."""
    return quote(name, safe="")


def _message(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return ""
    if isinstance(body, Mapping):
        return str(body.get("message") or body.get("error") or "")[:200]
    return ""
