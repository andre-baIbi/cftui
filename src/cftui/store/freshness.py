"""Per-view freshness. A failed refresh never moves the timestamp."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

STALE_FACTOR = 3


@dataclass
class Freshness:
    interval_s: float
    last_success: datetime | None = None
    last_attempt: datetime | None = None
    refreshing: bool = False
    error: str | None = None

    def start(self, now: datetime) -> None:
        self.refreshing = True
        self.last_attempt = now

    def succeed(self, now: datetime) -> None:
        self.refreshing = False
        self.last_success = now
        self.error = None

    def fail(self, reason: str) -> None:
        self.refreshing = False
        self.error = reason

    def is_stale(self, now: datetime) -> bool:
        if self.error is not None:
            return True
        if self.last_success is None:
            return False
        return (now - self.last_success).total_seconds() > STALE_FACTOR * self.interval_s

    def due(self, now: datetime) -> bool:
        if self.refreshing:
            return False
        reference = self.last_attempt or self.last_success
        if reference is None:
            return True
        return (now - reference).total_seconds() >= self.interval_s

    def state(self, now: datetime) -> str:
        if self.is_stale(now):
            return "STALE"
        if self.refreshing:
            return "REFRESHING"
        if self.last_success is None:
            return "LOADING"
        return "FRESH"

    def label(self, now: datetime) -> str:
        if self.last_success is None:
            if self.error:
                return f"STALE · never loaded · {self.error}"
            return "loading…"
        stamp = self.last_success.strftime("%H:%M:%S")
        age = max(int((now - self.last_success).total_seconds()), 0)
        if self.is_stale(now):
            text = f"STALE · updated {stamp} · {age}s ago"
            return f"{text} · {self.error}" if self.error else text
        suffix = " · refreshing" if self.refreshing else ""
        return f"updated {stamp} ({age}s){suffix}"
