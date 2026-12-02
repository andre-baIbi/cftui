"""Unit tests for pure logic and static read-only guarantees."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from cftui import commands
from cftui.api.allowlist import RULES, Guard, ReadOnlyViolation
from cftui.api.models import STATUS_ARGS, Build, normalize_status, parse_steps
from cftui.logs.assemble import assemble
from cftui.redact import Redactor
from cftui.store.freshness import Freshness

SRC = Path(__file__).resolve().parents[2] / "src" / "cftui"
NOW = datetime(2026, 12, 2, 13, 0, tzinfo=UTC)


# -- static guarantees ---------------------------------------------------------
def test_only_the_factory_builds_http_clients() -> None:
    offenders = []
    for path in SRC.rglob("*.py"):
        text = path.read_text()
        if re.search(r"httpx\.(Async)?Client\(", text) and path.name != "client.py":
            offenders.append(path.name)
    assert offenders == []


def test_writes_only_go_through_the_client_write_method() -> None:
    """V2: writes exist, but only CodefreshClient._write may send them (ADR 0004)."""
    raw = re.compile(r"\.(post|put|patch|delete|request)\(")
    for path in SRC.rglob("*.py"):
        text = path.read_text()
        if path.name in ("client.py", "allowlist.py"):
            continue
        assert not raw.search(text.replace("self.filters.remove(", "")), path
    client = (SRC / "api" / "client.py").read_text()
    assert client.count("self._http.request(") == 1  # inside _write only


def test_write_rules_never_run_or_destroy_builds_or_pipelines() -> None:
    from cftui.api.allowlist import WRITE_RULES

    assert {r.method for r in WRITE_RULES} <= {"PUT", "PATCH", "DELETE"}
    for rule in WRITE_RULES:
        assert not re.search(r"run|rebuild|approve|deny|terminate|progress|builds", rule.template)
        assert not (rule.method == "DELETE" and rule.template.startswith("/api/pipelines"))
        assert not (rule.method == "DELETE" and rule.template.startswith("/api/projects"))


def test_every_rule_is_a_read_endpoint() -> None:
    for rule in RULES:
        assert not re.search(r"rebuild|approve|deny|run|terminate|decrypt", rule.template)
        assert not {"decrypt", "decryptVariables"} & rule.params


@pytest.mark.parametrize(
    "path",
    [
        "/api/builds/rebuild/65a1b2c3d4e5f60718293a4b",
        "/api/builds/65a1b2c3d4e5f60718293a4bX",
        "/api/builds/../user/context",
        "/api/progress/download/65a1b2c3d4e5f60718293a4b",
        "/api/contexts/x/prepare",
        "/api/user/firebaseAuth",
    ],
)
def test_guard_refuses_lookalike_paths(path: str) -> None:
    with pytest.raises(ReadOnlyViolation):
        Guard().check("GET", httpx.URL(f"https://g.codefresh.io{path}"))


def test_signed_url_needs_permit_and_never_gets_auth() -> None:
    guard = Guard()
    url = "https://storage.example.com/l.json?sig=1"
    with pytest.raises(ReadOnlyViolation):
        guard.check("GET", httpx.URL(url))
    guard.permit_signed_url(url)
    assert guard.check("GET", httpx.URL(url)).send_auth is False
    with pytest.raises(ReadOnlyViolation):
        guard.permit_signed_url("https://g.codefresh.io/api/user")


# -- metrics (MET-002 / MET-003) ----------------------------------------------
def _build(status: str, created: int | None, started: int | None, finished: int | None) -> Build:
    def at(minutes: int | None) -> str | None:
        return (NOW - timedelta(minutes=minutes)).isoformat() if minutes is not None else None

    return Build.parse(
        {
            "id": "x",
            "status": status,
            "created": at(created),
            "started": at(started),
            "finished": at(finished),
        }
    )


def test_queue_time_is_started_minus_created() -> None:
    build = _build("success", 10, 8, 2)
    assert build.queue_time(NOW) == timedelta(minutes=2)
    assert build.run_time(NOW) == timedelta(minutes=6)


def test_missing_started_is_handled() -> None:
    assert _build("pending", 5, None, None).queue_time(NOW) == timedelta(minutes=5)
    assert _build("terminated", 5, None, 4).queue_time(NOW) is None
    assert _build("terminated", 5, None, 4).run_time(NOW) is None


@pytest.mark.parametrize(
    ("raw", "shown"),
    [
        ("error", "FAILED"),
        ("failure", "FAILED"),
        ("denied", "DENIED"),
        ("terminating", "TERMINATED"),
        ("elected", "PENDING"),
        ("pending-approval", "APPROVAL"),
        (None, "UNKNOWN"),
        ("brand-new", "BRAND-NEW"),
    ],
)
def test_status_normalization(raw: str | None, shown: str) -> None:
    assert normalize_status(raw) == shown


def test_status_args_map_to_api_values() -> None:
    assert STATUS_ARGS["failed"] == "error"
    assert set(STATUS_ARGS.values()) <= {
        "running",
        "pending",
        "pending-approval",
        "success",
        "error",
        "terminated",
    }


def test_parse_steps_uses_last_revision_and_orders_by_start() -> None:
    data = [
        {"context": {"stepsMetadata": {"old": {"status": "running"}}}},
        {
            "context": {
                "stepsMetadata": {
                    "b": {
                        "status": "success",
                        "startTimestamp": "2026-12-02T10:01:00Z",
                        "totalTime": 5,
                    },
                    "a": {"status": "error", "startTimestamp": "2026-12-02T10:00:00Z"},
                }
            }
        },
    ]
    steps = parse_steps(data)
    assert [s.name for s in steps] == ["a", "b"]
    assert steps[0].status == "FAILED"
    assert parse_steps({}) == [] and parse_steps([]) == []


# -- logs, redaction, freshness, commands -------------------------------------
def test_assemble_handles_duplicate_step_names_and_odd_shapes() -> None:
    log = assemble(
        {
            "steps": [
                {"name": "build", "logs": "a\nb", "creationTimeStamp": "2026-12-02T10:00:00Z"},
                {
                    "name": "build",
                    "logs": [{"message": "c"}],
                    "creationTimeStamp": "2026-12-02T10:01:00Z",
                },
                "garbage",
            ]
        }
    )
    assert log.step_names == ["build", "build (attempt 1)"]
    assert log.search("C") == [4]


def test_redactor_masks_key_headers_and_signed_queries() -> None:
    redact = Redactor(["abc.SECRETVALUE"])
    text = redact("Authorization: abc.SECRETVALUE https://h/x?auth=TOKEN1&a=1&X-Goog-Signature=S")
    assert "SECRETVALUE" not in text and "TOKEN1" not in text and "=S" not in text
    assert "a=1" in text


def test_freshness_never_moves_timestamp_on_failure() -> None:
    fresh = Freshness(interval_s=5)
    fresh.start(NOW)
    fresh.succeed(NOW)
    fresh.start(NOW + timedelta(seconds=10))
    fresh.fail("503 Service Unavailable")
    assert fresh.last_success == NOW
    assert fresh.label(NOW + timedelta(seconds=10)).startswith("STALE · updated")


def test_commands_parse_full_name_alias_and_suggestion() -> None:
    assert commands.parse("builds failed").command == commands.parse("b failed").command
    assert commands.parse(":api-calls").command is not None
    parsed = commands.parse("pipline")
    assert parsed.command is None and parsed.suggestion == "pipelines"


def test_tui_crash_output_has_no_locals_and_report_is_redacted(tmp_path: Path) -> None:
    from unittest.mock import MagicMock

    from cftui.api.audit import AuditLog
    from cftui.app import CfTui

    key = "65a1b2c3d4e5f60718293a4b.SECRETVALUE"
    app = CfTui(MagicMock(), AuditLog(), redactor=Redactor([key]), crash_dir=tmp_path)

    def failing() -> None:
        token = key  # a local that Textual's default handler would print
        raise RuntimeError(f"bad {token}")

    try:
        failing()
    except RuntimeError as exc:
        app._exception = exc
    app._close_messages_no_wait = lambda: None  # type: ignore[method-assign]
    app._fatal_error()
    shown = " ".join(str(r) for r in app._exit_renderables)
    assert "SECRETVALUE" not in shown and "Redacted report" in shown
    report = next(tmp_path.glob("crash-*.txt")).read_text()
    assert "SECRETVALUE" not in report and "RuntimeError" in report


def test_tags_and_short_names_are_parsed_tolerantly() -> None:
    from cftui.api.models import Pipeline, Project, fmt_tags

    project = Project.parse({"id": "1", "projectName": "infra", "tags": ["aws", " prod ", ""]})
    assert project.tags == ("aws", "prod")
    assert Project.parse({"id": "2", "projectName": "x"}).tags == ()
    pipe = Pipeline.parse(
        {
            "metadata": {
                "id": "3",
                "name": "infra/a/b",
                "project": "infra",
                "labels": {"tags": ["ops"]},
            }
        }
    )
    assert pipe.short_name == "a/b"
    assert pipe.tags == ("ops",)
    assert Pipeline.parse({"metadata": {"id": "4", "name": "lonely"}}).short_name == "lonely"
    assert fmt_tags(()) == "-" and fmt_tags(("a", "b")) == "a, b"
