"""In-memory audit of every request attempt, shown by the `api-calls` view."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class CallRecord:
    time: datetime
    method: str
    label: str
    outcome: str  # "sent" | "blocked" | "error"
    status: int | None = None
    elapsed_ms: int | None = None
    reason: str = ""

    @property
    def line(self) -> str:
        return f"{self.method} {self.label}"


class AuditLog:
    def __init__(self, maxlen: int = 2000, clock: Callable[[], datetime] | None = None) -> None:
        self._records: deque[CallRecord] = deque(maxlen=maxlen)
        self._clock = clock or (lambda: datetime.now().astimezone())
        self._listeners: list[Callable[[CallRecord], None]] = []

    def subscribe(self, listener: Callable[[CallRecord], None]) -> None:
        self._listeners.append(listener)

    def add(
        self,
        method: str,
        label: str,
        outcome: str,
        status: int | None = None,
        elapsed_ms: int | None = None,
        reason: str = "",
    ) -> CallRecord:
        record = CallRecord(self._clock(), method, label, outcome, status, elapsed_ms, reason)
        self._records.append(record)
        for listener in self._listeners:
            listener(record)
        return record

    def __iter__(self) -> Iterator[CallRecord]:
        return iter(list(self._records))

    def __len__(self) -> int:
        return len(self._records)

    def sent(self) -> list[CallRecord]:
        return [r for r in self._records if r.outcome != "blocked"]

    def count_since(self, since: datetime) -> int:
        return sum(1 for r in self._records if r.outcome != "blocked" and r.time >= since)
