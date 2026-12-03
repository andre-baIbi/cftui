"""Virtualized log viewer: only visible lines are rendered, so 100 MB logs stay usable."""

from __future__ import annotations

from typing import ClassVar

from rich.style import Style
from rich.text import Text
from textual.binding import Binding
from textual.geometry import Size
from textual.scroll_view import ScrollView
from textual.strip import Strip

from cftui.logs.assemble import BANNER_PREFIX
from cftui.palette import DEFAULT_PALETTE

_MATCH_STYLE = Style(reverse=True)
_CACHE_MAX = 2000


class LogView(ScrollView, can_focus=True):
    DEFAULT_CSS = """
    LogView { height: 1fr; scrollbar-size: 1 1; }
    """

    BINDINGS: ClassVar[list[Binding]] = [  # type: ignore[assignment]
        Binding("g", "top", "top", show=False),
        Binding("G", "bottom", "bottom", show=False),
        Binding("n", "next_match", "next match", show=False),
        Binding("N", "prev_match", "previous match", show=False),
        Binding("colon", "app.open_prompt(':')", "command", show=False),
        Binding("slash", "app.open_prompt('/')", "search", show=False),
        Binding("question_mark", "app.open_view('help')", "help", show=False),
        Binding("escape", "app.go_back", "back", show=False),
        Binding("r", "app.refresh_now", "refresh", show=False),
        Binding("e", "app.edit_item", "edit", show=False),
    ]

    def __init__(self, *, id: str | None = None) -> None:
        super().__init__(id=id)
        self.lines: list[str] = []
        self.matches: list[int] = []
        self.match_index = -1
        self._cache: dict[int, Text] = {}

    # -- content ------------------------------------------------------------
    def set_lines(self, lines: list[str]) -> None:
        self.lines = lines
        self.matches = []
        self.match_index = -1
        self._cache.clear()
        width = max(map(len, lines), default=0) if len(lines) < 200_000 else 400
        self.virtual_size = Size(width + 1, len(lines))
        self.scroll_to(0, 0, animate=False)
        self.refresh()

    def set_matches(self, matches: list[int]) -> None:
        self.matches = matches
        self.match_index = -1
        self._cache.clear()
        if matches:
            self.action_next_match()
        self.refresh()

    @property
    def current_match(self) -> int | None:
        if 0 <= self.match_index < len(self.matches):
            return self.matches[self.match_index]
        return None

    # -- rendering ----------------------------------------------------------
    def _text(self, index: int) -> Text:
        cached = self._cache.get(index)
        if cached is not None:
            return cached
        line = self.lines[index]
        if line.startswith(BANNER_PREFIX):
            palette = getattr(self.app, "palette", DEFAULT_PALETTE)
            text = Text(line, style=Style(bold=True, color=palette.primary))
        else:
            text = Text.from_ansi(line)
            text.no_wrap = True
        if index == self.current_match:
            text.stylize(_MATCH_STYLE)
        if len(self._cache) > _CACHE_MAX:
            self._cache.clear()
        self._cache[index] = text
        return text

    def render_line(self, y: int) -> Strip:
        scroll_x, scroll_y = self.scroll_offset
        index = scroll_y + y
        width = self.scrollable_content_region.width
        base = self.rich_style  # the app background and text color (PAL-006)
        if index >= len(self.lines):
            return Strip.blank(width, base)
        segments = [
            seg for seg in self._text(index).render(self.app.console, end="") if seg.text != "\n"
        ]
        strip = Strip(segments).crop(scroll_x, scroll_x + width)
        if strip.cell_length < width:
            strip = strip.extend_cell_length(width)
        # Unstyled log text would otherwise use the terminal's own colors.
        return strip.apply_style(base)

    # -- actions ------------------------------------------------------------
    def jump_to(self, index: int) -> None:
        target = max(index - self.scrollable_content_region.height // 2, 0)
        self.scroll_to(y=target, animate=False)
        self.refresh()

    def action_top(self) -> None:
        self.scroll_to(y=0, animate=False)

    def action_bottom(self) -> None:
        self.scroll_to(y=max(len(self.lines) - 1, 0), animate=False)

    def action_next_match(self) -> None:
        if not self.matches:
            return
        self.match_index = (self.match_index + 1) % len(self.matches)
        self._cache.clear()
        self.jump_to(self.matches[self.match_index])

    def action_prev_match(self) -> None:
        if not self.matches:
            return
        self.match_index = (self.match_index - 1) % len(self.matches)
        self._cache.clear()
        self.jump_to(self.matches[self.match_index])
