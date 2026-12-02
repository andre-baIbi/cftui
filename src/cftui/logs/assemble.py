"""Turn the finished-log JSON into one step-ordered list of lines."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from cftui.api.models import parse_time
from cftui.logs.sanitize import plain, sanitize_line

BANNER_PREFIX = "── Step: "
_TS_PREFIX = re.compile(r"^\[\d{4}-\d{2}-\d{2}T[^\]]*\]\s?")


@dataclass
class AssembledLog:
    lines: list[str] = field(default_factory=list)
    step_starts: dict[str, int] = field(default_factory=dict)
    step_ranges: dict[str, tuple[int, int]] = field(default_factory=dict)

    @property
    def step_names(self) -> list[str]:
        return list(self.step_starts)

    def step_lines(self, name: str) -> list[str]:
        start, end = self.step_ranges[name]
        return self.lines[start:end]

    def search(self, needle: str) -> list[int]:
        """Line indexes containing *needle* (case-insensitive), ignoring colors."""
        if not needle:
            return []
        low = needle.lower()
        return [i for i, line in enumerate(self.lines) if low in plain(line).lower()]


def _iter_lines(logs: Any) -> Iterable[str]:
    if isinstance(logs, str):
        yield from logs.splitlines()
        return
    if isinstance(logs, Mapping):
        logs = list(logs.values())
    if not isinstance(logs, list):
        return
    for chunk in logs:
        if isinstance(chunk, Mapping):
            chunk = chunk.get("message", chunk.get("line", ""))
        if not isinstance(chunk, str):
            chunk = str(chunk)
        yield from chunk.splitlines() or [""]


def assemble(data: Mapping[str, Any]) -> AssembledLog:
    steps = data.get("steps") or []
    if not isinstance(steps, list):
        steps = []
    epoch = datetime.max.replace(tzinfo=UTC)

    def order(step: Mapping[str, Any]) -> datetime:
        return parse_time(step.get("creationTimeStamp")) or epoch

    result = AssembledLog()
    for step in sorted((s for s in steps if isinstance(s, Mapping)), key=order):
        name = str(step.get("name", "?"))
        if name in result.step_starts:
            name = f"{name} (attempt {sum(1 for n in result.step_starts if n.startswith(name))})"
        status = str(step.get("status", "")).upper()
        result.step_starts[name] = len(result.lines)
        result.lines.append(f"{BANNER_PREFIX}{name} [{status}] ──")
        first = len(result.lines)
        result.lines.extend(sanitize_line(line) for line in _iter_lines(step.get("logs")))
        result.step_ranges[name] = (first, len(result.lines))
    return result


def strip_timestamp(line: str) -> str:
    return _TS_PREFIX.sub("", line, count=1)
