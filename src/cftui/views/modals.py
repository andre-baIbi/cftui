"""Dialogs for V2 writes: a confirmation with a summary, and a variable form."""

from __future__ import annotations

from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Static

MAX_LINES = 40


class ConfirmScreen(ModalScreen[bool]):
    """y applies, n or esc cancels. The default is to cancel."""

    DEFAULT_CSS = """
    ConfirmScreen { align: center middle; }
    #confirm { width: 90%; max-width: 110; height: auto; max-height: 90%;
               border: heavy $error; background: $panel; padding: 1 2; }
    #confirm-title { text-style: bold; color: $error; }
    #confirm-hint { color: $text-muted; margin-top: 1; }
    """
    BINDINGS: ClassVar[list[Binding]] = [  # type: ignore[assignment]
        Binding("y", "answer(True)", "yes"),
        Binding("n", "answer(False)", "no"),
        Binding("escape", "answer(False)", "cancel"),
    ]

    def __init__(self, title: str, lines: list[str]) -> None:
        super().__init__()
        self.title_text = title
        shown = lines[:MAX_LINES]
        if len(lines) > MAX_LINES:
            shown.append(f"… {len(lines) - MAX_LINES} more lines")
        self.lines = shown

    @property
    def text(self) -> str:
        return "\n".join([self.title_text, *self.lines])

    def compose(self) -> ComposeResult:
        with Vertical(id="confirm"):
            yield Static(self.title_text, id="confirm-title", markup=False)
            yield Static("\n".join(self.lines), id="confirm-body", markup=False)
            yield Static("y = apply · n / esc = cancel", id="confirm-hint")

    def action_answer(self, value: bool) -> None:
        self.dismiss(value)
