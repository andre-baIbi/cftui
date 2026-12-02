"""Colon-command registry. Each command has one full name and one alias.

Full names are lowercase and hyphenated; aliases are short lowercase words.
Every command opens a read-only view. There are no mutating commands.
"""

from __future__ import annotations

from dataclasses import dataclass

from cftui.fuzzy import closest


@dataclass(frozen=True)
class Command:
    name: str
    alias: str
    view: str
    args: str = ""
    help: str = ""


COMMANDS: tuple[Command, ...] = (
    Command("projects", "pj", "projects", "[filter]", "list projects"),
    Command("pipelines", "pp", "pipelines", "[filter]", "list pipelines (scoped to project)"),
    Command("builds", "b", "builds", "[status]", "list builds (scoped to pipeline)"),
    Command("steps", "st", "steps", "", "steps of the selected build"),
    Command("logs", "l", "logs", "", "full log of the selected build"),
    Command("api-calls", "ac", "api-calls", "", "every request sent or blocked"),
    Command("who-am-i", "me", "who-am-i", "", "account, user and key scopes"),
    Command("workflow", "wf", "workflow", "", "pipeline YAML and where its steps live"),
    Command("triggers", "tr", "triggers", "", "git and event triggers of the pipeline"),
    Command("variables", "var", "variables", "", "variables of the pipeline or project"),
    Command("settings", "set", "settings", "", "pipeline configuration"),
    Command("read-write", "rw", "read-write", "", "enable changes for this session"),
    Command("read-only", "ro", "read-only", "", "go back to read-only"),
    Command("filters", "fl", "filters", "", "list saved filters"),
    Command("save-filter", "sf", "save-filter", "[text]", "save the current filter as default"),
    Command("clear-filter", "cf", "clear-filter", "", "remove this screen's saved filter"),
    Command("help", "h", "help", "", "keys and commands"),
    Command("quit", "q", "quit", "", "exit"),
)

_BY_WORD: dict[str, Command] = {}
for _command in COMMANDS:
    _BY_WORD[_command.name] = _command
    _BY_WORD[_command.alias] = _command


@dataclass(frozen=True)
class ParsedCommand:
    command: Command | None
    args: list[str]
    word: str
    suggestion: str | None = None

    @property
    def error(self) -> str | None:
        if self.command is not None:
            return None
        if not self.word:
            return "empty command"
        hint = f" — did you mean '{self.suggestion}'?" if self.suggestion else ""
        return f"unknown command '{self.word}'{hint}"


def lookup(word: str) -> Command | None:
    return _BY_WORD.get(word.lower())


def parse(text: str) -> ParsedCommand:
    parts = text.strip().lstrip(":").split()
    if not parts:
        return ParsedCommand(None, [], "")
    word, args = parts[0].lower(), parts[1:]
    command = lookup(word)
    if command is None:
        suggestion = closest(word, [c.name for c in COMMANDS])
        return ParsedCommand(None, args, word, suggestion)
    return ParsedCommand(command, args, word)


def help_lines() -> list[str]:
    return [f"{c.name} ({c.alias})" for c in COMMANDS]
