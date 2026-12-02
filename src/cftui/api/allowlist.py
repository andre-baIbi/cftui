"""The allow-list. It is a code constant on purpose: it is not configurable.

Every outgoing request must match exactly one rule (method + host + path template +
query parameters). Anything else is refused before the network. Mutating GET endpoints
(for example /api/builds/rebuild/{id} or .../pending-approval/approve) match no rule.

Write rules (PUT, PATCH, DELETE) only apply after the user enables read + write mode for
the session (ADR 0004). Run, terminate, approve, deny, restart and pipeline deletion are
never allowed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

import httpx

API_HOST: Final = "g.codefresh.io"
API_BASE: Final = f"https://{API_HOST}/api"

OID: Final = r"[0-9a-f]{24}"
_OID_RE: Final = re.compile(OID)

# One URL-encoded path segment, e.g. a pipeline name "project%2Fpipeline".
SEGMENT: Final = r"(?:[A-Za-z0-9_.~-]|%[0-9A-Fa-f]{2})+"

SECRET_PARAMS: Final = frozenset({"decrypt", "decryptVariables", "decryptvariables"})


@dataclass(frozen=True)
class Rule:
    name: str
    template: str
    params: frozenset[str]
    method: str = "GET"

    @property
    def regex(self) -> re.Pattern[str]:
        pattern = re.escape(self.template)
        pattern = pattern.replace(re.escape("{oid}"), OID)
        pattern = pattern.replace(re.escape("{name}"), SEGMENT)
        pattern = pattern.replace(re.escape("{event}"), SEGMENT)
        return re.compile(pattern)


RULES: Final[tuple[Rule, ...]] = (
    Rule("user", "/api/user", frozenset()),
    Rule("key", "/api/auth/key/{oid}", frozenset()),
    Rule("projects", "/api/projects", frozenset({"limit", "offset", "name"})),
    Rule("project", "/api/projects/{oid}", frozenset()),
    Rule("pipelines", "/api/pipelines", frozenset({"limit", "offset", "projectId", "id"})),
    Rule(
        "builds",
        "/api/workflow",
        frozenset(
            {
                "limit",
                "page",
                "status",
                "pipeline",
                "branchName",
                "startDate",
                "endDate",
                "paginationReset",
                "paginationDirection",
            }
        ),
    ),
    Rule("build", "/api/builds/{oid}", frozenset()),
    Rule("steps", "/api/workflow/{oid}/context-revision", frozenset()),
    Rule("progress", "/api/progress/{oid}", frozenset()),
    Rule("pipeline", "/api/pipelines/{name}", frozenset()),
    Rule("event-triggers", "/api/hermes/triggers/pipeline/{oid}", frozenset()),
)

# Only used in read + write mode.
WRITE_RULES: Final[tuple[Rule, ...]] = (
    Rule("pipeline-replace", "/api/pipelines/{name}", frozenset(), method="PUT"),
    Rule("project-patch", "/api/projects/{oid}", frozenset(), method="PATCH"),
    Rule("event-trigger-delete", "/api/hermes/triggers/{event}/{oid}", frozenset(), "DELETE"),
)

SIGNED_LOG_RULE: Final = Rule("signed-log", "{signed-url}", frozenset())


class ReadOnlyViolation(Exception):
    """A request was refused by the allow-list before reaching the network."""

    def __init__(self, reason: str, label: str, method: str) -> None:
        super().__init__(f"read-only violation: {reason}")
        self.reason = reason
        self.label = label
        self.method = method


@dataclass(frozen=True)
class Decision:
    rule: Rule
    label: str
    send_auth: bool


def label_for(url: httpx.URL) -> str:
    """Display form of a URL for the audit log: no query string, ids templated."""
    path = _OID_RE.sub("{oid}", url.path)
    if url.host == API_HOST:
        return path
    return f"{url.host}/…"


def _raw_path(url: httpx.URL) -> str:
    return url.raw_path.decode("ascii").split("?", 1)[0]


class Guard:
    """Decides whether a request may leave the process."""

    def __init__(self) -> None:
        self._signed_urls: set[str] = set()
        self.write_enabled = False

    def permit_signed_url(self, url: str) -> None:
        """Allow GET (without credentials) to a log URL the Codefresh API itself returned."""
        parsed = httpx.URL(url)
        if parsed.scheme != "https" or parsed.host == API_HOST or not parsed.host:
            raise ReadOnlyViolation(
                "signed log URL must be https on a non-API host", label_for(parsed), "GET"
            )
        self._signed_urls.add(str(parsed))

    def check(self, method: str, url: httpx.URL) -> Decision:
        label = label_for(url)
        method = method.upper()
        if method != "GET" and not self.write_enabled:
            raise ReadOnlyViolation(f"method {method} not allowed in read-only mode", label, method)
        if url.scheme != "https":
            raise ReadOnlyViolation("only https is allowed", label, method)

        if url.host != API_HOST:
            if method == "GET" and str(url) in self._signed_urls:
                return Decision(SIGNED_LOG_RULE, label, send_auth=False)
            raise ReadOnlyViolation(f"host not allowed: {url.host}", label, method)

        if url.port not in (None, 443):
            raise ReadOnlyViolation("port not allowed", label, method)

        if ".." in url.path:
            raise ReadOnlyViolation("path traversal is not allowed", label, method)
        rules = RULES if method == "GET" else WRITE_RULES
        raw = _raw_path(url)
        rule = next((r for r in rules if r.method == method and r.regex.fullmatch(raw)), None)
        if rule is None:
            if method != "GET":
                raise ReadOnlyViolation(f"write not allowed: {method} {label}", label, method)
            raise ReadOnlyViolation(f"path not allowed: {label}", label, method)
        label = rule.template

        for key in url.params:
            if key in SECRET_PARAMS or key.lower() in SECRET_PARAMS:
                raise ReadOnlyViolation(f"secret-revealing parameter {key}", label, method)
            if key not in rule.params:
                raise ReadOnlyViolation(f"parameter not allowed: {key}", label, method)
        return Decision(rule, label, send_auth=True)
