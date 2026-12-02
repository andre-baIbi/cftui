"""Dialogs for V2 writes: a confirmation with a summary, and a variable form."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Checkbox, Input, Static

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


@dataclass(frozen=True)
class VariableInput:
    key: str
    value: str
    encrypted: bool


class VariableForm(ModalScreen[VariableInput | None]):
    """Add (key editable) or edit (key fixed) a variable. ctrl+s or enter saves."""

    DEFAULT_CSS = """
    VariableForm { align: center middle; }
    #form { width: 70; height: auto; border: heavy $primary; background: $panel; padding: 1 2; }
    #form Input { margin-bottom: 1; }
    #form-hint { color: $text-muted; }
    """
    BINDINGS: ClassVar[list[Binding]] = [  # type: ignore[assignment]
        Binding("ctrl+s", "save", "save"),
        Binding("escape", "cancel", "cancel"),
    ]

    def __init__(self, title: str, key: str = "", value: str = "", encrypted: bool = False):
        super().__init__()
        self.form_title = title
        self.editing = bool(key)
        self.initial = VariableInput(key, value, encrypted)

    def compose(self) -> ComposeResult:
        with Vertical(id="form"):
            yield Static(self.form_title, markup=False)
            yield Input(self.initial.key, placeholder="NAME", id="var-key", disabled=self.editing)
            yield Input(
                self.initial.value,
                placeholder="new value (the current value is hidden)"
                if self.initial.encrypted
                else "value",
                password=self.initial.encrypted,
                id="var-value",
            )
            yield Checkbox("encrypted", self.initial.encrypted, id="var-encrypted")
            yield Static("ctrl+s / enter = continue · esc = cancel", id="form-hint")

    def on_mount(self) -> None:
        self.query_one("#var-value" if self.editing else "#var-key", Input).focus()

    def on_checkbox_changed(self, event: Checkbox.Changed) -> None:
        self.query_one("#var-value", Input).password = event.value

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "var-key":
            self.query_one("#var-value", Input).focus()
        else:
            self.action_save()

    def action_save(self) -> None:
        self.dismiss(
            VariableInput(
                key=self.query_one("#var-key", Input).value.strip(),
                value=self.query_one("#var-value", Input).value,
                encrypted=self.query_one("#var-encrypted", Checkbox).value,
            )
        )

    def action_cancel(self) -> None:
        self.dismiss(None)
