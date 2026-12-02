"""Terminal-safe log text. Keeps SGR colors; removes every other control sequence."""

from __future__ import annotations

import re

# Any escape sequence: CSI, OSC (BEL or ST terminated), DCS/SOS/PM/APC strings, 2-byte ESC.
_ESC_ANY = re.compile(
    r"\x1b(?:"
    r"\[[0-?]*[ -/]*[@-~]"
    r"|\][^\x07\x1b]*(?:\x07|\x1b\\)?"
    r"|[PX^_][^\x1b]*(?:\x1b\\)?"
    r"|.?)",
    re.DOTALL,
)
_SGR = re.compile(r"\x1b\[[0-9;:]*m")
# C0 controls except TAB and ESC, plus DEL and C1 controls.
_CTRL = re.compile(r"[\x00-\x08\x0a-\x1a\x1c-\x1f\x7f\x80-\x9f]")
_CTRL_FAST = re.compile(r"[\x00-\x08\x0a-\x1f\x7f\x80-\x9f]")


def _keep_sgr(match: re.Match[str]) -> str:
    text = match.group(0)
    return text if _SGR.fullmatch(text) else ""


def sanitize_line(line: str) -> str:
    """Return *line* with only SGR (color) sequences left as escape codes."""
    if "\r" in line:
        line = line.rstrip("\r")
        if "\r" in line:  # progress bars: keep what the terminal would finally show
            line = line.rsplit("\r", 1)[-1]
    if not _CTRL_FAST.search(line):
        return line
    return _CTRL.sub("", _ESC_ANY.sub(_keep_sgr, line))


def plain(line: str) -> str:
    """Text without any escape sequence (for search)."""
    if "\x1b" not in line:
        return line
    return _SGR.sub("", line)
