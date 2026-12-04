"""Splash screen: only the cftui logo, for a few seconds after start (SPL-001).

It is a layer over the main screen, not a pushed Screen: the app queries its widgets on the
active screen, and the data that loads behind the splash must still be drawn (SPL-006).
"""

from __future__ import annotations

from collections.abc import Callable
from functools import cache
from importlib.resources import files

from rich.text import Text
from textual import events
from textual.widgets import Static

SPLASH_SECONDS = 3.0
WORD_LINES = 5  # the last lines of the logo spell "CFTUI"


@cache
def logo() -> str:
    return files("cftui").joinpath("assets/logo.txt").read_text(encoding="utf-8").rstrip("\n")


def _trim(lines: list[str]) -> list[str]:
    lines = [line.rstrip() for line in lines]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    indent = min(len(line) - len(line.lstrip()) for line in lines if line)
    return [line[indent:] for line in lines]


def _size(lines: list[str]) -> tuple[int, int]:
    return max(len(line) for line in lines), len(lines)


@cache
def full_logo() -> tuple[str, ...]:
    return tuple(_trim(logo().splitlines()))


@cache
def word() -> tuple[str, ...]:
    return tuple(_trim(logo().splitlines()[-WORD_LINES:]))


def pick_art(width: int, height: int) -> tuple[str, ...] | None:
    """The largest art that fits the terminal, or None (SPL-002)."""
    for art in (full_logo(), word()):
        art_width, art_height = _size(list(art))
        if art_width <= width and art_height <= height:
            return art
    return None


class Splash(Static, can_focus=True):
    """Covers the whole screen. A key or a click closes it; the key does nothing else."""

    DEFAULT_CSS = """
    Splash {
        layer: splash;
        width: 100%;
        height: 100%;
        content-align: center middle;
    }
    """

    def __init__(
        self,
        art: tuple[str, ...],
        color: str,
        background: str,
        on_close: Callable[[], None] | None = None,
    ) -> None:
        self.art = art
        width = _size(list(art))[0]
        text = Text("\n".join(line.ljust(width) for line in art), style=color, no_wrap=True)
        super().__init__(text, id="splash")
        self.styles.background = background
        self._on_close = on_close
        self._dismissed = False

    def close(self) -> None:
        if self._dismissed:
            return
        self._dismissed = True
        app = self.app
        self.remove()
        if self._on_close is not None:
            app.call_after_refresh(self._on_close)

    @property
    def closed(self) -> bool:
        return self._dismissed

    def on_key(self, event: events.Key) -> None:
        event.stop()
        event.prevent_default()
        self.close()

    def on_click(self, event: events.Click) -> None:
        event.stop()
        self.close()
