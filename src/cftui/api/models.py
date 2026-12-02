"""Typed views of Codefresh Classic responses. Parsing is tolerant: the official spec
has no response schemas, so every field has fallbacks and may be missing."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

JSON = Mapping[str, Any]

# Raw API status -> display status.
STATUS_DISPLAY: dict[str, str] = {
    "running": "RUNNING",
    "pending": "PENDING",
    "elected": "PENDING",
    "delayed": "DELAYED",
    "pending-approval": "APPROVAL",
    "success": "SUCCESS",
    "error": "FAILED",
    "failure": "FAILED",
    "terminated": "TERMINATED",
    "terminating": "TERMINATED",
    "denied": "DENIED",
}

ACTIVE_STATUSES = frozenset({"RUNNING", "PENDING", "DELAYED", "APPROVAL"})
FINISHED_STATUSES = frozenset({"SUCCESS", "FAILED", "TERMINATED", "DENIED"})

# `:builds <arg>` -> raw API value for the `status` query parameter.
STATUS_ARGS: dict[str, str] = {
    "running": "running",
    "pending": "pending",
    "pending-approval": "pending-approval",
    "success": "success",
    "failed": "error",
    "terminated": "terminated",
}


def normalize_status(raw: str | None) -> str:
    if not raw:
        return "UNKNOWN"
    return STATUS_DISPLAY.get(raw.lower(), raw.upper())


def _first(data: JSON, *keys: str, default: Any = None) -> Any:
    for key in keys:
        value = data.get(key)
        if value not in (None, ""):
            return value
    return default


def parse_time(value: Any) -> datetime | None:
    if value in (None, "", 0):
        return None
    try:
        if isinstance(value, int | float):
            seconds = value / 1000 if value > 10**11 else value
            return datetime.fromtimestamp(seconds, tz=UTC)
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except (ValueError, OverflowError, OSError):
        return None


def fmt_duration(delta: timedelta | None) -> str:
    if delta is None:
        return "-"
    seconds = int(delta.total_seconds())
    if seconds < 0:
        return "-"
    if seconds < 60:
        return f"{seconds}s"
    minutes, secs = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}m{secs:02d}s"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours}h{minutes:02d}m"
    return f"{hours // 24}d{hours % 24}h"


def fmt_age(moment: datetime | None, now: datetime) -> str:
    if moment is None:
        return "-"
    seconds = int((now - moment).total_seconds())
    if seconds < 60:
        return f"{max(seconds, 0)}s"
    if seconds < 3600:
        return f"{seconds // 60}m"
    if seconds < 86400:
        return f"{seconds // 3600}h"
    return f"{seconds // 86400}d"


# English names on purpose: strftime would follow the machine locale (e.g. "seg", "nov").
_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def fmt_date(moment: datetime | None, now: datetime) -> str:
    """Date relative to *now*, in the time zone of *now*.

    today 09:59 · yesterday 23:59 · Mon 18:30 (2-6 days ago) · Nov 25 23:59 (same year) ·
    2025-12-31 23:59 (other years)
    """
    if moment is None:
        return "-"
    local = moment.astimezone(now.tzinfo)
    days = (now.date() - local.date()).days
    clock = local.strftime("%H:%M")
    if days == 0:
        return f"today {clock}"
    if days == 1:
        return f"yesterday {clock}"
    if 1 < days < 7:
        return f"{_DAYS[local.weekday()]} {clock}"
    if local.year == now.year:
        return f"{_MONTHS[local.month - 1]} {local.day:02d} {clock}"
    return f"{local.strftime('%Y-%m-%d')} {clock}"


def _person(data: JSON, *keys: str) -> str:
    """First non-empty person field; nested {"userName": ...} objects are accepted."""
    for key in keys:
        value = data.get(key)
        if isinstance(value, Mapping):
            value = _first(value, "userName", "name", "login")
        if value not in (None, ""):
            return str(value)
    return "-"


# Field order for the decision table in builds_columns.feature (BLD-002).
COMMITTER_FIELDS = ("commitAuthor", "committer", "commitAuthorName")
EXECUTOR_FIELDS = ("userName", "initiator", "triggeredBy", "user")


def _tags(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, list | tuple):
        return ()
    return tuple(str(t).strip() for t in value if str(t).strip())


def fmt_tags(tags: tuple[str, ...]) -> str:
    return ", ".join(tags) if tags else "-"


@dataclass(frozen=True)
class Project:
    id: str
    name: str
    tags: tuple[str, ...] = ()
    raw: JSON = field(repr=False, compare=False, default_factory=dict)

    @classmethod
    def parse(cls, data: JSON) -> Project:
        return cls(
            id=str(_first(data, "id", "_id", default="")),
            name=str(_first(data, "projectName", "name", default="?")),
            tags=_tags(data.get("tags")),
            raw=data,
        )


@dataclass(frozen=True)
class Pipeline:
    id: str
    name: str
    project: str
    project_id: str
    tags: tuple[str, ...] = ()
    raw: JSON = field(repr=False, compare=False, default_factory=dict)

    @property
    def short_name(self) -> str:
        """The pipeline name without its "<project>/" prefix."""
        if self.project and self.name.startswith(f"{self.project}/"):
            return self.name[len(self.project) + 1 :]
        return self.name.split("/", 1)[-1]

    @classmethod
    def parse(cls, data: JSON) -> Pipeline:
        meta: JSON = data.get("metadata") or data
        name = str(_first(meta, "name", "fullName", default="?"))
        project = str(_first(meta, "project", default=name.split("/")[0] if "/" in name else ""))
        labels = meta.get("labels")
        tags = labels.get("tags") if isinstance(labels, Mapping) else meta.get("tags")
        return cls(
            id=str(_first(meta, "id", "_id", default="")),
            name=name,
            project=project,
            project_id=str(_first(meta, "projectId", default="")),
            tags=_tags(tags),
            raw=data,
        )


@dataclass(frozen=True)
class Build:
    id: str
    raw_status: str
    pipeline_name: str
    pipeline_id: str
    branch: str
    revision: str
    trigger: str
    created: datetime | None
    started: datetime | None
    finished: datetime | None
    progress_id: str | None
    committer: str = "-"
    executor: str = "-"
    raw: JSON = field(repr=False, compare=False, default_factory=dict)

    @property
    def status(self) -> str:
        return normalize_status(self.raw_status)

    @property
    def is_active(self) -> bool:
        return self.status in ACTIVE_STATUSES

    @property
    def is_finished(self) -> bool:
        return self.status in FINISHED_STATUSES

    @property
    def short_sha(self) -> str:
        return self.revision[:7] if self.revision else "-"

    def queue_time(self, now: datetime) -> timedelta | None:
        """Time between creation and start. Unknown if the build never started."""
        if self.created is None:
            return None
        if self.started is None:
            return now - self.created if self.is_active else None
        return self.started - self.created

    def run_time(self, now: datetime) -> timedelta | None:
        if self.started is None:
            return None
        end = self.finished or (now if self.is_active else None)
        return end - self.started if end else None

    @classmethod
    def parse(cls, data: JSON) -> Build:
        progress = data.get("progress")
        if isinstance(progress, Mapping):
            progress = _first(progress, "id", "_id")
        return cls(
            id=str(_first(data, "id", "_id", default="")),
            raw_status=str(_first(data, "status", default="")),
            pipeline_name=str(_first(data, "pipelineName", "serviceName", default="?")),
            pipeline_id=str(_first(data, "serviceId", "pipeline", default="")),
            branch=str(_first(data, "branchName", "branch", default="-")),
            revision=str(_first(data, "revision", "sha", default="")),
            trigger=str(_first(data, "pipelineTriggerName", "trigger", default="-")),
            created=parse_time(_first(data, "created")),
            started=parse_time(_first(data, "started")),
            finished=parse_time(_first(data, "finished")),
            progress_id=str(progress) if progress else None,
            committer=_person(data, *COMMITTER_FIELDS),
            executor=_person(data, *EXECUTOR_FIELDS),
            raw=data,
        )


@dataclass(frozen=True)
class Step:
    name: str
    raw_status: str
    started: datetime | None
    finished: datetime | None
    total_ms: int | None
    attempt: int | None
    max_attempts: int | None

    @property
    def status(self) -> str:
        return normalize_status(self.raw_status)

    def duration(self, now: datetime) -> timedelta | None:
        if self.total_ms is not None:
            return timedelta(milliseconds=self.total_ms)
        if self.started is None:
            return None
        end = self.finished or now
        return end - self.started


def parse_steps(context_revisions: Any) -> list[Step]:
    """Steps from GET /workflow/{id}/context-revision (array; last item is current)."""
    if not isinstance(context_revisions, list) or not context_revisions:
        return []
    last = context_revisions[-1]
    if not isinstance(last, Mapping):
        return []
    context = last.get("context") or {}
    metadata = context.get("stepsMetadata") or {}
    steps: list[Step] = []
    for name, info in metadata.items():
        if not isinstance(info, Mapping):
            continue
        total = info.get("totalTime")
        steps.append(
            Step(
                name=str(name),
                raw_status=str(_first(info, "status", "result", default="")),
                started=parse_time(info.get("startTimestamp")),
                finished=parse_time(info.get("finishTimestamp")),
                total_ms=int(total) if isinstance(total, int | float) else None,
                attempt=info.get("currentAttempt"),
                max_attempts=info.get("maxAttempts"),
            )
        )
    epoch = datetime.max.replace(tzinfo=UTC)
    steps.sort(key=lambda s: s.started or epoch)
    return steps


@dataclass(frozen=True)
class Identity:
    user: str
    account: str

    @classmethod
    def parse(cls, data: JSON) -> Identity:
        return cls(
            user=str(_first(data, "userName", "name", default="?")),
            account=str(_first(data, "activeAccountName", "account", default="?")),
        )
