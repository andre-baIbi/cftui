"""Redaction of secrets in any text that leaves the process memory."""

from __future__ import annotations

import logging
import os
import re
import sys
import traceback
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from types import TracebackType

REDACTED = "[REDACTED]"

_HEADER_RE = re.compile(r"(?i)(authorization\s*[:=]\s*)(['\"]?)[^\s'\",}]+")
_QUERY_SECRET_RE = re.compile(
    r"(?i)([?&](?:auth|authorization|token|access_token|key|sig|signature|"
    r"x-goog-[a-z-]+|x-amz-[a-z-]+|googleaccessid|expires)=)[^&\s'\"#]+"
)


class Redactor:
    """Replaces known secret values and secret-shaped patterns with [REDACTED]."""

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        self._secrets: set[str] = set()
        for secret in secrets:
            self.add(secret)

    def add(self, secret: str) -> None:
        if secret and len(secret) >= 6:
            self._secrets.add(secret)

    def __call__(self, text: str) -> str:
        for secret in sorted(self._secrets, key=len, reverse=True):
            text = text.replace(secret, REDACTED)
        text = _HEADER_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}{REDACTED}", text)
        return _QUERY_SECRET_RE.sub(lambda m: f"{m.group(1)}{REDACTED}", text)


class RedactingFilter(logging.Filter):
    def __init__(self, redactor: Redactor) -> None:
        super().__init__()
        self._redact = redactor

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = self._redact(record.getMessage())
        record.args = None
        if record.exc_info:
            record.exc_text = self._redact("".join(traceback.format_exception(*record.exc_info)))
            record.exc_info = None
        return True


def _open_private(path: Path, mode: str = "a") -> int:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    flags = os.O_WRONLY | os.O_CREAT | (os.O_APPEND if mode == "a" else os.O_TRUNC)
    fd = os.open(path, flags, 0o600)
    os.chmod(path, 0o600)
    return fd


def setup_debug_log(path: Path, redactor: Redactor) -> logging.Logger:
    logger = logging.getLogger("cftui")
    logger.setLevel(logging.INFO)
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    fd = _open_private(path)
    stream = os.fdopen(fd, "a", encoding="utf-8")
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    handler.addFilter(RedactingFilter(redactor))
    logger.addHandler(handler)
    logger.propagate = False
    return logger


def format_crash(
    exc_type: type[BaseException],
    exc: BaseException,
    tb: TracebackType | None,
    redactor: Redactor,
) -> str:
    lines = [f"cftui crash report {datetime.now().astimezone().isoformat(timespec='seconds')}"]
    try:
        request = getattr(exc, "request", None)
    except Exception:
        request = None
    if request is not None:
        try:
            lines.append(f"Request: {request.method} {request.url}")
            for name, value in request.headers.items():
                shown = REDACTED if name.lower() == "authorization" else value
                lines.append(f"{name.title()}: {shown}")
        except Exception:  # noqa: S110 - best effort only
            pass
    lines.append("".join(traceback.format_exception(exc_type, exc, tb)))
    return redactor("\n".join(lines))


def write_crash_report(
    directory: Path,
    exc_type: type[BaseException],
    exc: BaseException,
    tb: TracebackType | None,
    redactor: Redactor,
) -> Path:
    stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
    path = directory / f"crash-{stamp}.txt"
    fd = _open_private(path, mode="w")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(format_crash(exc_type, exc, tb, redactor))
    return path


def install_excepthook(directory: Path, redactor: Redactor) -> None:
    def hook(exc_type: type[BaseException], exc: BaseException, tb: TracebackType | None) -> None:
        path = write_crash_report(directory, exc_type, exc, tb, redactor)
        sys.stderr.write(redactor(f"cftui crashed: {exc_type.__name__}. Report: {path}\n"))

    sys.excepthook = hook
