"""k9s-style Textual application. Every view is read-only."""

from __future__ import annotations

import contextlib
import logging
import os
import shlex
import subprocess
import tempfile
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any, ClassVar

from rich.cells import cell_len
from rich.text import Text
from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.widgets import DataTable, Input, LoadingIndicator, Static

from cftui import commands, spec
from cftui.api.allowlist import ReadOnlyViolation
from cftui.api.audit import AuditLog, CallRecord
from cftui.api.client import pipeline_path
from cftui.api.errors import ApiError
from cftui.api.models import (
    STATUS_ARGS,
    Build,
    Identity,
    Pipeline,
    Project,
    Step,
    fmt_age,
    fmt_date,
    fmt_duration,
    fmt_tags,
)
from cftui.filters import SavedFilters, label_for
from cftui.fuzzy import fuzzy_filter
from cftui.palette import DEFAULT_PALETTE, TABLE_CSS, Palette
from cftui.redact import Redactor, write_crash_report
from cftui.store.service import INTERVALS_S, DataService, builds_key, counts_key
from cftui.views.log_view import LogView
from cftui.views.modals import ConfirmScreen
from cftui.views.splash import SPLASH_SECONDS, Splash, pick_art

log = logging.getLogger("cftui.app")


KEY_HELP: tuple[tuple[str, str], ...] = (
    ("enter", "open the selected item"),
    ("esc", "clear filter, or go back"),
    (":", "command prompt"),
    ("/", "filter rows (fuzzy) / search in log"),
    ("l", "full log of the selected build"),
    ("r", "refresh now"),
    ("n / N", "next / previous search match (log)"),
    ("g / G", "top / bottom (table or log)"),
    ("1 … 5", "pipeline: builds, workflow, triggers, variables, settings"),
    ("v", "variables of the selected or current project"),
    ("s", "variables: sort by name / original order"),
    ("e", "edit the inline workflow in $EDITOR — read + write only"),
    ("d", "delete a trigger — read + write only"),
    ("space", "enable or disable a git trigger — read + write only"),
    ("?", "this help"),
    ("ctrl+c", "quit"),
)

RESOURCE_VIEWS = frozenset({"projects", "pipelines", "builds", "steps"})
SECTIONS = ("builds", "workflow", "triggers", "variables", "settings")
PIPELINE_VIEWS = frozenset({"pipeline", "workflow", "triggers", "settings"})
LOG_VIEWS = frozenset({"logs", "workflow"})
LOADING_NOUNS = {
    "projects": "projects",
    "pipelines": "pipelines",
    "builds": "builds",
    "steps": "steps",
    "logs": "log",
    "pipeline": "pipeline",
    "workflow": "workflow",
    "triggers": "triggers",
    "variables": "variables",
    "settings": "settings",
}
RO_HINT = "read-only: run :read-write (rw) to enable changes"
RW_BANNER = "READ + WRITE ENABLED · every change asks for confirmation · :read-only (ro) to go back"
MASKED_HINT = (
    "blocked: {name} has encrypted variables, and a change would overwrite them with *****"
)
VARIABLES_READ_ONLY = "variables are read-only in cftui: change them in the Codefresh UI"
SORTED_BY_NAME = "variables: sorted by name (s: original order)"
SORTED_ORIGINAL = "variables: original order (s: sort by name)"
SORT_ONLY_VARIABLES = "s sorts the variables view only"
MAX_COLUMN_WIDTH = 80


@dataclass(frozen=True)
class Scope:
    view: str
    project: Project | None = None
    pipeline: Pipeline | None = None
    build: Build | None = None
    status: str | None = None  # raw API status value
    step: str | None = None
    filter: str = ""
    text_filter: str = ""  # :projects <filter> / :pipelines <filter>
    owner: str = "pipeline"  # variables view: "pipeline" or "project"

    @property
    def title(self) -> str:
        if self.view in PIPELINE_VIEWS and self.pipeline:
            return f"{self.view}({self.pipeline.name})"
        if self.view == "variables":
            if self.owner == "project" and self.project:
                return f"variables(project {self.project.name})"
            if self.pipeline:
                return f"variables({self.pipeline.name})"
        if self.view == "pipelines" and self.project:
            return f"pipelines({self.project.name})"
        if self.view == "builds":
            parts = [
                p for p in (self.pipeline.name if self.pipeline else "", self.status or "") if p
            ]
            return f"builds({', '.join(parts)})" if parts else "builds(all)"
        if self.view in ("steps", "logs") and self.build:
            name = f"{self.build.pipeline_name} {self.build.short_sha}"
            return f"{self.view}({name}{' · ' + self.step if self.step else ''})"
        return self.view

    @property
    def crumb(self) -> str:
        if self.view == "projects":
            return "projects"
        if self.view == "pipelines":
            return self.project.name if self.project else "pipelines"
        if self.view == "builds":
            return "builds"
        if self.view == "steps":
            return self.build.short_sha if self.build else "steps"
        if self.view == "logs":
            return self.step or "logs"
        if self.view == "pipeline":
            return self.pipeline.short_name if self.pipeline else "pipeline"
        return self.view


class ResourceTable(DataTable[Any]):
    BINDINGS: ClassVar[list[Binding]] = [  # type: ignore[assignment]
        Binding("colon", "app.open_prompt(':')", "command", show=False),
        Binding("slash", "app.open_prompt('/')", "filter", show=False),
        Binding("question_mark", "app.open_view('help')", "help", show=False),
        Binding("escape", "app.go_back", "back", show=False),
        Binding("r", "app.refresh_now", "refresh", show=False),
        Binding("l", "app.open_log", "logs", show=False),
        Binding("g", "scroll_top", "top", show=False),
        Binding("G", "scroll_bottom", "bottom", show=False),
        Binding("a", "app.add_item", "add", show=False),
        Binding("e", "app.edit_item", "edit", show=False),
        Binding("d", "app.delete_item", "delete", show=False),
        Binding("space", "app.toggle_item", "toggle", show=False),
        Binding("v", "app.open_variables", "variables", show=False),
        Binding("s", "app.sort_variables", "sort", show=False),
        *(
            Binding(str(i), f"app.open_section({i})", SECTIONS[i - 1], show=False)
            for i in range(1, len(SECTIONS) + 1)
        ),
    ]


FILTERABLE_HINT = "filters can be saved in the projects, pipelines and builds views"


def filter_key(scope: Scope) -> str | None:
    """The screen a saved filter belongs to (see cftui.filters)."""
    if scope.view == "projects":
        return "projects"
    if scope.view == "pipelines":
        return f"pipelines:{scope.project.name if scope.project else '*'}"
    if scope.view == "builds":
        return f"builds:{scope.pipeline.name if scope.pipeline else '*'}"
    return None


def _count(counts: dict[str, int | None], pipeline_id: str) -> str:
    if pipeline_id not in counts:
        return "…"
    value = counts[pipeline_id]
    return "?" if value is None else str(value)


def _fit(text: str, width: int) -> str:
    """Shorten *text* to *width* cells with a trailing ellipsis."""
    return text if cell_len(text) <= width else text[: width - 1] + "…"


def _plain(cell: Any) -> str:
    return cell.plain if isinstance(cell, Text) else str(cell)


def _name_and_tags(item: Project | Pipeline) -> str:
    return " ".join((item.name, *item.tags))


class LoadingPane(Vertical, can_focus=True):
    """Shown instead of a view until its first load succeeds (or fails)."""

    BINDINGS: ClassVar[list[Binding]] = [  # type: ignore[assignment]
        Binding("colon", "app.open_prompt(':')", "command", show=False),
        Binding("question_mark", "app.open_view('help')", "help", show=False),
        Binding("escape", "app.go_back", "back", show=False),
        Binding("r", "app.refresh_now", "refresh", show=False),
    ]

    def compose(self) -> ComposeResult:
        yield LoadingIndicator(id="spinner")
        yield Static(id="loading-text")


class CfTui(App[None]):
    TITLE = "cftui"
    ENABLE_COMMAND_PALETTE = False
    CSS = (
        """
    Screen { background: $background; layers: default splash; }
    #header { height: 1; background: $panel; color: $text; padding: 0 1; }
    #title { height: 1; color: $accent; padding: 0 1; }
    #table { height: 1fr; border: none; }
    #log { height: 1fr; }
    #loading { height: 1fr; align: center middle; }
    #spinner { height: 1; }
    #loading-text { width: 100%; text-align: center; color: $text-muted; }
    #prompt { height: 1; border: none; padding: 0 1; display: none; }
    #prompt.-visible { display: block; }
    #flash { height: 1; padding: 0 1; color: $warning; }
    #crumbs { height: 1; padding: 0 1; background: $panel; }
    #rw-banner { height: 1; padding: 0 1; background: $error; color: $background;
                 text-style: bold; display: none; }
    .hidden { display: none; }
    """
        + TABLE_CSS
    )
    BINDINGS: ClassVar[list[Binding]] = [  # type: ignore[assignment]
        Binding("ctrl+c", "quit", "quit", show=False, priority=True),
    ]

    def __init__(
        self,
        service: DataService,
        audit: AuditLog,
        *,
        key_id: str | None = None,
        warnings: list[str] | None = None,
        clock: Callable[[], datetime] | None = None,
        tick_s: float = 1.0,
        redactor: Redactor | None = None,
        crash_dir: Path | None = None,
        palette: Palette | None = None,
        filters: SavedFilters | None = None,
        editor: Callable[[Path], None] | None = None,
        splash: bool = False,
        splash_s: float = SPLASH_SECONDS,
    ) -> None:
        super().__init__()
        self.splash_enabled = splash
        self.splash_s = splash_s
        self.editor = editor or self._run_editor
        self.filters = filters or SavedFilters()
        self.palette = palette or DEFAULT_PALETTE
        theme = self.palette.theme()
        self.register_theme(theme)
        self.theme = theme.name
        self.redactor = redactor or Redactor()
        self.crash_dir = crash_dir
        self.service = service
        self.audit = audit
        self.key_id = key_id
        self.startup_warnings = [*(warnings or []), *self.filters.warnings]
        self.clock = clock or (lambda: datetime.now().astimezone())
        self.tick_s = tick_s
        self.identity: Identity | None = None
        self.scopes: list[Scope] = [Scope("projects")]
        self.prompt_mode = ":"
        self.flash_text = ""
        self.throttled = False
        self.violation: str | None = None
        self._row_keys: list[Any] = []
        self.variables_by_name = False  # session-wide order of the variables views (VAR-012)
        self._scopes_info: list[str] | None = None
        self._log_key: tuple[Any, ...] | None = None
        audit.subscribe(self._on_call)

    # -- crash handling -----------------------------------------------------
    def _fatal_error(self) -> None:
        """Replace Textual's traceback (which prints local variables) with a redacted report."""
        exc = self._exception
        name = type(exc).__name__ if exc else "error"
        message = f"cftui crashed: {name}."
        if exc is not None and self.crash_dir is not None:
            path = write_crash_report(
                self.crash_dir, type(exc), exc, exc.__traceback__, self.redactor
            )
            message += f" Redacted report: {path}"
        self._exit_renderables.append(
            Text(self.redactor(message), style=f"bold {self.palette.error}")
        )
        self._close_messages_no_wait()

    # -- layout -------------------------------------------------------------
    def compose(self) -> ComposeResult:
        yield Static(id="header")
        yield Static(RW_BANNER, id="rw-banner")
        yield Static(id="title")
        yield ResourceTable(id="table", cursor_type="row", zebra_stripes=True)
        yield LogView(id="log")
        yield LoadingPane(id="loading")
        yield Input(id="prompt")
        yield Static(id="flash")
        yield Static(id="crumbs")

    @property
    def scope(self) -> Scope:
        return self.scopes[-1]

    @property
    def table(self) -> ResourceTable:
        return self.query_one("#table", ResourceTable)

    @property
    def log_view(self) -> LogView:
        return self.query_one("#log", LogView)

    async def on_mount(self) -> None:
        if self.startup_warnings:
            self.flash(" · ".join(self.startup_warnings), level="warning")
        self.set_interval(self.tick_s, self._tick)
        self.run_worker(self._load_identity(), group="identity")
        self.render_view()
        self.refresh_source(self.scope)
        self._focus_view()
        if self.splash_enabled:
            self._show_splash()

    def _show_splash(self) -> None:
        """Only the logo, for splash_s seconds; the data loads behind it (SPL-001, SPL-006)."""
        art = pick_art(self.size.width, self.size.height)
        if art is None:
            return
        splash = Splash(art, self.palette.primary, self.palette.background, self._focus_view)
        self.screen.mount(splash)
        splash.focus()
        self.set_timer(self.splash_s, splash.close)

    @property
    def splash_shown(self) -> bool:
        return any(not s.closed for s in self.screen.query(Splash))

    # -- status / header ----------------------------------------------------
    def flash(self, text: str, level: str = "info") -> None:
        self.flash_text = text
        color = {"error": self.palette.error, "warning": self.palette.warning}.get(level, "")
        self.query_one("#flash", Static).update(Text(text, style=color))

    def _on_call(self, record: CallRecord) -> None:
        if record.outcome == "blocked":
            self.violation = f"read-only violation: {record.reason}"
            with contextlib.suppress(Exception):  # widgets may not exist yet
                self.flash(self.violation, level="error")
        if self.is_running and self.scope.view == "api-calls":
            self.call_later(self.render_view)

    def set_throttled(self, active: bool) -> None:
        self.throttled = active
        if self.is_running:
            self.update_chrome()

    def update_chrome(self) -> None:
        now = self.clock()
        who = f"ctx:{self.identity.account}/{self.identity.user}" if self.identity else "ctx:…"
        last = self.service.last_success()
        tz = now.strftime("%Z") or now.strftime("%z")
        last_text = f"last success {last.strftime('%H:%M:%S')} {tz}" if last else "no data yet"
        header = Text()
        header.append(" cftui ", style="bold")
        header.append(f" {who} ")
        if self.write_enabled:
            header.append(" [RW] ", style=f"bold {self.palette.background} on {self.palette.error}")
        else:
            header.append(
                " [RO] ", style=f"bold {self.palette.background} on {self.palette.accent}"
            )
        if self.throttled:
            header.append(
                " throttled ", style=f"bold {self.palette.background} on {self.palette.warning}"
            )
        header.append(f"  {last_text}   ?:help  ::cmd  /:filter")
        self.query_one("#header", Static).update(header)

        title = f"─ {self.scope.title}"
        if self.scope.view in RESOURCE_VIEWS and self.load_state(self.scope) is None:
            title += f"[{len(self._row_keys)}]"
        if self.scope.view == "variables" and self.variables_by_name:
            title += " [by name]"
        if self.scope.filter:
            title += f" </{self.scope.filter}>"
            key = filter_key(self.scope)
            if key and self.filters.get(key) == self.scope.filter:
                title += " [saved]"
        fresh = self._current_freshness()
        right = fresh.label(now) if fresh else ""
        style = f"bold {self.palette.error}" if fresh and fresh.is_stale(now) else ""
        line = Text(f"{title} ─── ")
        line.append(right, style=style)
        self.query_one("#title", Static).update(line)
        crumbs = Text()
        for scope in self.scopes:
            crumbs.append(f" <{scope.crumb}>", style="bold" if scope is self.scope else "dim")
        self.query_one("#crumbs", Static).update(crumbs)

    # -- data sources -------------------------------------------------------
    def _source(self, scope: Scope) -> tuple[str, float] | None:
        if scope.view == "projects":
            return "projects", INTERVALS_S["projects"]
        if scope.view == "pipelines":
            return "pipelines", INTERVALS_S["pipelines"]
        if scope.view == "builds":
            key = builds_key(scope.status, scope.pipeline.id if scope.pipeline else None)
            pager = self.service.pagers.get(key)
            active = pager is not None and any(b.is_active for b in pager.items)
            return key, INTERVALS_S["builds-active" if active else "builds-idle"]
        if scope.view == "steps" and scope.build:
            return f"steps:{scope.build.id}", INTERVALS_S["steps"]
        if scope.view == "logs" and scope.build:
            return f"log:{scope.build.id}", INTERVALS_S["log"]
        if scope.view == "variables" and scope.owner == "project" and scope.project:
            return f"project:{scope.project.id}", INTERVALS_S["pipelines"]
        if (scope.view in PIPELINE_VIEWS or scope.view == "variables") and scope.pipeline:
            return f"pipeline:{scope.pipeline.name}", INTERVALS_S["pipelines"]
        return None

    def _current_freshness(self) -> Any:
        source = self._source(self.scope)
        if source is None:
            return None
        return self.service.fresh(*source)

    def _tick(self) -> None:
        self.update_chrome()
        self._tick_counts()
        source = self._source(self.scope)
        if source is None:
            return
        key, interval = source
        fresh = self.service.fresh(key, interval)
        if not fresh.due(self.clock()):
            return
        view, build = self.scope.view, self.scope.build
        if view == "steps" and build and not self._build_active() and fresh.last_success:
            return
        if view == "logs" and build and build.id in self.service.logs:
            return
        self.refresh_source(self.scope)

    def _tick_counts(self) -> None:
        project = self.scope.project
        if self.scope.view != "pipelines" or project is None or not self.service.pipelines:
            return
        fresh = self.service.fresh(counts_key(project.id), INTERVALS_S["counts"])
        if fresh.due(self.clock()):
            self.refresh_counts(project)

    def refresh_counts(self, project: Project) -> None:
        """Load the build counts of *project*'s pipelines in the background (PL-001)."""
        key = counts_key(project.id)
        fresh = self.service.fresh(key, INTERVALS_S["counts"])
        if fresh.refreshing:
            return
        fresh.start(self.clock())
        pipelines = self.service.pipelines_for(project)

        async def load() -> None:
            await self.service.load_build_counts(pipelines)
            fresh.succeed(self.clock())
            if key in self._dependencies(self.scope):
                self.render_view()

        self.run_worker(load(), group=key, exclusive=True)

    def _build_active(self) -> bool:
        build = self.scope.build
        if build is None:
            return False
        current = self.service.builds.get(build.id, build)
        return current.is_active

    def refresh_source(self, scope: Scope) -> None:
        source = self._source(scope)
        if source is None:
            return
        key, interval = source
        fresh = self.service.fresh(key, interval)
        if fresh.refreshing:
            return
        fresh.start(self.clock())
        self.update_chrome()
        self.run_worker(self._refresh(scope, key, interval), group=key, exclusive=True)
        if scope.view == "projects" and not self.service.pipelines:
            # Pipeline counts load in the background; projects show as soon as they arrive.
            self.refresh_source(Scope("pipelines"))

    async def _refresh(self, scope: Scope, key: str, interval: float) -> None:
        fresh = self.service.fresh(key, interval)
        try:
            await self._loader(scope)()
        except ReadOnlyViolation as exc:
            fresh.fail(f"read-only violation: {exc.reason}")
        except ApiError as exc:
            fresh.fail(exc.reason)
            if exc.kind == "unauthorized":
                self.flash(f"{exc.reason} — check the token file", level="error")
            log.info("refresh %s failed: %s", key, exc.reason)
        else:
            fresh.succeed(self.clock())
        if key in self._dependencies(self.scope):
            self.render_view()
        else:
            self.update_chrome()
        if key == "pipelines":
            self._tick_counts()

    def _dependencies(self, scope: Scope) -> set[str]:
        source = self._source(scope)
        keys = {source[0]} if source else set()
        if scope.view == "projects":
            keys.add("pipelines")
        if scope.view == "pipelines" and scope.project is not None:
            keys.add(counts_key(scope.project.id))
        return keys

    def _loader(self, scope: Scope) -> Callable[[], Awaitable[Any]]:
        service = self.service
        if scope.view == "projects":
            return service.load_projects
        if scope.view == "pipelines":
            return service.load_pipelines
        if scope.view == "builds":
            pager = service.pager(scope.status, scope.pipeline.id if scope.pipeline else None)
            return pager.reload
        if scope.view == "steps" and scope.build:
            build_id = scope.build.id

            async def load_steps() -> None:
                await service.refresh_build(build_id)
                await service.load_steps(build_id)

            return load_steps
        if scope.view == "logs" and scope.build:
            build_id = scope.build.id

            async def load_log() -> None:
                build = await service.refresh_build(build_id)
                if build.is_finished:
                    await service.load_log(build)

            return load_log
        if scope.view == "variables" and scope.owner == "project" and scope.project:
            project_id = scope.project.id

            async def load_project() -> None:
                await service.load_project(project_id)

            return load_project
        if (scope.view in PIPELINE_VIEWS or scope.view == "variables") and scope.pipeline:
            pipeline = scope.pipeline

            async def load_pipeline() -> None:
                await service.load_pipeline(pipeline)

            return load_pipeline

        async def noop() -> None:
            return None

        return noop

    async def _load_identity(self) -> None:
        try:
            self.identity = await self.service.client.whoami()
        except ApiError as exc:
            self.flash(exc.reason, level="error")
        except ReadOnlyViolation:
            pass
        if self.key_id:
            self._scopes_info = await self.service.client.key_scopes(self.key_id)
        self.update_chrome()

    # -- rendering ----------------------------------------------------------
    def load_state(self, scope: Scope) -> tuple[str, str] | None:
        """("loading" | "error", text) until the first load of *scope* succeeds."""
        noun = LOADING_NOUNS.get(scope.view)
        source = self._source(scope)
        if noun is None or source is None:
            return None
        if scope.view == "logs" and scope.build and scope.build.id in self.service.logs:
            return None
        fresh = self.service.fresh(*source)
        if fresh.last_success is not None:
            return None
        if fresh.error and not fresh.refreshing:
            return "error", f"Could not load {noun}: {fresh.error} · press r to retry"
        return "loading", f"Loading {noun}…"

    def render_view(self) -> None:
        scope = self.scope
        is_log = scope.view in LOG_VIEWS
        self.query_one("#rw-banner", Static).display = self.write_enabled
        state = self.load_state(scope)
        pane = self.query_one("#loading", LoadingPane)
        pane.display = state is not None
        self.table.display = not is_log and state is None
        self.log_view.display = is_log and state is None
        if state is not None:
            self.query_one("#spinner", LoadingIndicator).display = state[0] == "loading"
            self.query_one("#loading-text", Static).update(state[1])
        if is_log:
            self._render_log(scope)
        else:
            self._render_table(scope)
        self._focus_view()
        self.update_chrome()

    def _focus_view(self, *, from_prompt: bool = False) -> None:
        if self.splash_shown:
            return  # the splash keeps the focus until it closes (SPL-004)
        if not from_prompt and self.query_one("#prompt", Input).has_focus:
            return
        pane = self.query_one("#loading", LoadingPane)
        if pane.display:
            target: Any = pane
        elif self.scope.view in LOG_VIEWS:
            target = self.log_view
        else:
            target = self.table
        # Always request focus: an earlier request may still be pending (focus is applied
        # later), and the last request must win.
        target.focus(scroll_visible=False)

    def _render_log(self, scope: Scope) -> None:
        if scope.view == "workflow":
            obj = self.service.pipeline_objs.get(scope.pipeline.name) if scope.pipeline else None
            if obj is None:
                self._set_log_once(["loading workflow…"])
                return
            lines = [*spec.workflow_source(obj).header, "", *spec.to_yaml(obj).splitlines()]
            self._set_log_once(lines)
            return
        build = scope.build
        if build is None:
            self.log_view.set_lines(["no build selected — open a build first"])
            return
        current = self.service.builds.get(build.id, build)
        assembled = self.service.logs.get(build.id)
        if assembled is None:
            if current.is_active:
                message = f"build is {current.status}: full log available when the build finishes"
            else:
                message = "loading log…"
            self._set_log_once([message])
            return
        lines = (
            assembled.step_lines(scope.step)
            if scope.step in assembled.step_ranges
            else assembled.lines
        )
        if not lines:
            lines = ["(this build has no log lines)"]
        self._set_log_once(lines)

    def _set_log_once(self, lines: list[str]) -> None:
        """Replace the log content only when it changed, so refreshes keep the scroll."""
        scope = self.scope
        key = (scope.build.id if scope.build else None, scope.step, len(lines), lines[0])
        if self._log_key != key:
            self._log_key = key
            self.log_view.set_lines(lines)

    def _rows(self, scope: Scope) -> tuple[list[str], list[tuple[Any, ...]], list[Any]]:
        now = self.clock()
        service = self.service
        rows: list[tuple[Any, ...]]
        if scope.view == "projects":
            items: list[Any] = service.projects
            for query in (scope.text_filter, scope.filter):
                if query:
                    items = fuzzy_filter(query, items, _name_and_tags)
            loaded = self.service.fresh("pipelines", INTERVALS_S["pipelines"]).last_success
            rows = [
                (p.name, str(len(service.pipelines_for(p))) if loaded else "…", fmt_tags(p.tags))
                for p in items
            ]
            return ["NAME", "PIPELINES", "TAGS"], rows, items
        if scope.view == "pipelines":
            items = service.pipelines_for(scope.project)
            for query in (scope.text_filter, scope.filter):
                if query:
                    items = fuzzy_filter(query, items, _name_and_tags)
            if scope.project is None:  # global view: no counts (one request per pipeline)
                rows = [(p.short_name, p.project or "-", fmt_tags(p.tags)) for p in items]
                return ["NAME", "PROJECT", "TAGS"], rows, items
            counts = service.build_counts
            rows = [
                (p.short_name, p.project or "-", fmt_tags(p.tags), _count(counts, p.id))
                for p in items
            ]
            return ["NAME", "PROJECT", "TAGS", "BUILDS"], rows, items
        if scope.view == "builds":
            pager = service.pagers.get(
                builds_key(scope.status, scope.pipeline.id if scope.pipeline else None)
            )
            items = list(pager.items) if pager else []
            if scope.filter:

                def build_key(b: Build) -> str:
                    iso = b.created.astimezone(now.tzinfo).strftime("%Y-%m-%d") if b.created else ""
                    return " ".join(
                        (
                            b.pipeline_name,
                            b.branch,
                            b.revision,
                            b.committer,
                            b.executor,
                            fmt_date(b.created, now),
                            iso,
                        )
                    )

                items = fuzzy_filter(scope.filter, items, build_key)
            rows = [
                (
                    Text(b.status, style=self.palette.status_style(b.status), justify="left"),
                    _fit(b.pipeline_name, 40),
                    _fit(b.branch, 24),
                    b.short_sha,
                    _fit(b.committer, 20),
                    _fit(b.executor, 20),
                    fmt_date(b.created, now),
                    fmt_age(b.created, now),
                    fmt_duration(b.queue_time(now)),
                    fmt_duration(b.run_time(now)),
                    _fit(b.trigger, 16),
                )
                for b in items
            ]
            cols = [
                "STATUS",
                "PIPELINE",
                "BRANCH",
                "SHA",
                "COMMITTER",
                "EXECUTOR",
                "DATE",
                "AGE",
                "QUEUE",
                "RUN",
                "TRIGGER",
            ]
            return cols, rows, items
        if scope.view == "steps" and scope.build:
            steps: list[Step] = service.steps.get(scope.build.id, [])
            items = steps
            if scope.filter:
                items = fuzzy_filter(scope.filter, steps, lambda s: s.name)
            rows = [
                (
                    s.name,
                    Text(s.status, style=self.palette.status_style(s.status), justify="left"),
                    fmt_duration(s.duration(now)),
                    f"{s.attempt}/{s.max_attempts}" if s.max_attempts else "-",
                )
                for s in items
            ]
            return ["NAME", "STATUS", "DURATION", "ATTEMPT"], rows, items
        if scope.view == "api-calls":
            records = list(self.audit)[::-1]
            rows = [
                (
                    r.time.strftime("%H:%M:%S"),
                    r.method,
                    r.label,
                    Text(
                        r.outcome,
                        style=f"bold {self.palette.error}" if r.outcome == "blocked" else "",
                        justify="left",
                    ),
                    str(r.status or "-"),
                    str(r.elapsed_ms if r.elapsed_ms is not None else "-"),
                    r.reason,
                )
                for r in records
            ]
            cols = ["TIME", "METHOD", "PATH", "OUTCOME", "STATUS", "MS", "REASON"]
            return cols, rows, records
        if scope.view == "pipeline" and scope.pipeline:
            obj = service.pipeline_objs.get(scope.pipeline.name, {})
            events = service.events.get(scope.pipeline.id)
            count = service.build_counts.get(scope.pipeline.id)
            summary = spec.section_summaries(obj, events, count)
            rows = [(name, summary[name]) for name in SECTIONS]
            return ["SECTION", "SUMMARY"], rows, list(SECTIONS)
        if scope.view == "variables":
            target = self._variables_target()
            vars_ = spec.variables(target[0], target[1]) if target else []
            if scope.filter:
                vars_ = fuzzy_filter(scope.filter, vars_, lambda v: v.key)
            if self.variables_by_name:
                # Case ignored; keys that differ only in case: uppercase first (VAR-015).
                vars_ = sorted(vars_, key=lambda v: (v.key.casefold(), v.key))
            rows = [(v.key, v.shown, "yes" if v.encrypted else "no") for v in vars_]
            return ["KEY", "VALUE", "ENCRYPTED"], rows, vars_
        if scope.view == "triggers" and scope.pipeline:
            obj = service.pipeline_objs.get(scope.pipeline.name, {})
            triggers = spec.git_triggers(obj) + (service.events.get(scope.pipeline.id) or [])
            rows = [
                (
                    t.name,
                    t.type,
                    _fit(t.source, 40),
                    _fit(t.events, 30),
                    _fit(t.branch, 24),
                    "enabled" if t.enabled else "disabled",
                )
                for t in triggers
            ]
            cols = ["NAME", "TYPE", "SOURCE", "EVENTS", "BRANCH", "STATUS"]
            return cols, rows, triggers
        if scope.view == "settings" and scope.pipeline:
            obj = service.pipeline_objs.get(scope.pipeline.name, {})
            rows = list(spec.settings_rows(obj))
            return ["FIELD", "VALUE"], rows, [None] * len(rows)
        if scope.view == "filters":
            saved = self.filters.items()
            rows = [(label_for(key), text) for key, text in saved]
            return ["VIEW", "FILTER"], rows, [None] * len(rows)
        if scope.view == "who-am-i":
            ident = self.identity
            scopes = ", ".join(self._scopes_info) if self._scopes_info else "unknown"
            rows = [
                ("account", ident.account if ident else "…"),
                ("user", ident.user if ident else "…"),
                ("key", "[REDACTED]"),
                ("key scopes", scopes),
                ("mode", "read-only (allow-list enforced in the HTTP transport)"),
            ]
            return ["FIELD", "VALUE"], rows, [None] * len(rows)
        if scope.view == "help":
            rows = [(k, d) for k, d in KEY_HELP]
            rows += [
                (f":{c.name} ({c.alias}) {c.args}".rstrip(), c.help) for c in commands.COMMANDS
            ]
            return ["KEY / COMMAND", "DESCRIPTION"], rows, [None] * len(rows)
        return [], [], []

    def _render_table(self, scope: Scope) -> None:
        table = self.table
        columns, rows, keys = self._rows(scope)
        cursor = table.cursor_row if table.row_count else 0
        table.clear(columns=True)
        # Fixed widths computed from the data. With auto widths, rows added right after the
        # columns could render with the header widths ("auto  automac…", UI-005).
        for index, label in enumerate(columns):
            width = max([cell_len(label)] + [cell_len(_plain(row[index])) for row in rows])
            table.add_column(label, width=min(width, MAX_COLUMN_WIDTH))
        for row in rows:
            table.add_row(*row)
        table.refresh()
        self._row_keys = keys
        if rows:
            table.move_cursor(row=min(cursor, len(rows) - 1), animate=False)

    # -- navigation ---------------------------------------------------------
    def push(self, scope: Scope) -> None:
        self.scopes.append(self._with_saved_filter(scope))
        self._after_navigation()

    def jump(self, scope: Scope) -> None:
        """Resource commands reset the stack, like k9s."""
        self.scopes = [self._with_saved_filter(scope)]
        self._after_navigation()

    def _with_saved_filter(self, scope: Scope) -> Scope:
        key = filter_key(scope)
        saved = self.filters.get(key) if key else None
        return replace(scope, filter=saved) if saved and not scope.filter else scope

    # -- V2: pipeline sections and writes ---------------------------------
    @property
    def write_enabled(self) -> bool:
        return self.service.client.guard.write_enabled

    def _enable_writes(self) -> None:
        def answered(yes: bool | None) -> None:
            if yes:
                self.service.client.guard.write_enabled = True
                self.render_view()
                self.flash("read + write enabled for this session", level="warning")

        self.push_screen(
            ConfirmScreen("Enable changes (read + write) for this session?", []), answered
        )

    def _disable_writes(self) -> None:
        self.service.client.guard.write_enabled = False
        self.render_view()
        self.flash("read-only")

    def _target_pipeline(self) -> Pipeline | None:
        if self.scope.pipeline is not None:
            return self.scope.pipeline
        item = self.selected() if self.scope.view == "pipelines" else None
        return item if isinstance(item, Pipeline) else None

    def action_open_section(self, number: int) -> None:
        scope = self.scope
        if scope.view != "pipeline" or not 1 <= number <= len(SECTIONS):
            return
        section = SECTIONS[number - 1]
        self.push(Scope(section, project=scope.project, pipeline=scope.pipeline))

    def action_open_variables(self, from_command: bool = False) -> None:
        scope = self.scope
        pipeline = self._target_pipeline() if from_command else None
        if pipeline is not None:
            self.push(Scope("variables", project=scope.project, pipeline=pipeline))
            return
        project = self.selected() if scope.view == "projects" else scope.project
        if isinstance(project, Project):
            self.push(Scope("variables", project=project, owner="project"))
        elif from_command:
            self.flash("open a pipeline or select a project first", level="warning")

    def _variables_target(self) -> tuple[Mapping[str, Any], str] | None:
        scope = self.scope
        if scope.owner == "project" and scope.project:
            obj = self.service.project_objs.get(scope.project.id)
            return (obj, "project") if obj is not None else None
        if scope.pipeline:
            obj = self.service.pipeline_objs.get(scope.pipeline.name)
            return (obj, "pipeline") if obj is not None else None
        return None

    def _can_write(self, obj: Mapping[str, Any] | None, kind: str | None) -> bool:
        if not self.write_enabled:
            self.flash(RO_HINT, level="warning")
            return False
        if obj is None:
            self.flash("still loading: try again in a moment", level="warning")
            return False
        if kind and spec.has_encrypted(obj, kind):
            # ADR 0005: a PUT resends the variables, and Codefresh saves "*****" as the value.
            name = (obj.get("metadata") or {}).get("name", "this pipeline")
            self.flash(MASKED_HINT.format(name=name), level="error")
            return False
        return True

    def _propose(
        self,
        request_line: str,
        change: spec.Change,
        send: Callable[[], Awaitable[Any]],
        reload: Callable[[], Awaitable[Any]],
    ) -> None:
        def answered(yes: bool | None) -> None:
            if not yes:
                self.flash("cancelled")
                return

            async def apply() -> None:
                try:
                    await send()
                except ApiError as exc:
                    self.flash(f"change not applied: {exc.reason}", level="error")
                    return
                except ReadOnlyViolation as exc:
                    self.flash(f"change not applied: {exc.reason}", level="error")
                    return
                with contextlib.suppress(ApiError):
                    await reload()
                self.render_view()
                self.flash(change.done)

            self.run_worker(apply(), group="write", exclusive=True)

        self.push_screen(ConfirmScreen(request_line, change.summary), answered)

    def _propose_pipeline(self, pipeline: Pipeline, change: spec.Change) -> None:
        client, service = self.service.client, self.service
        self._propose(
            f"PUT /api/pipelines/{pipeline_path(pipeline.name)}",
            change,
            lambda: client.replace_pipeline(pipeline.name, change.body),
            lambda: service.load_pipeline(pipeline),
        )

    def _apply_spec(
        self, build: Callable[[], spec.Change], propose: Callable[[spec.Change], None]
    ) -> None:
        try:
            change = build()
        except spec.SpecError as exc:
            self.flash(str(exc), level="warning")
            return
        propose(change)

    def action_add_item(self) -> None:
        if self.scope.view == "variables":
            self._variables_read_only()

    def action_sort_variables(self) -> None:
        """Switch the variables between the original order and the order by name (VAR-013).

        The order is a screen setting: it never sends a request (VAR-019).
        """
        if self.scope.view != "variables":
            self.flash(SORT_ONLY_VARIABLES)
            return
        selected = self.selected()
        self.variables_by_name = not self.variables_by_name
        self.render_view()
        if selected in self._row_keys:
            self.table.move_cursor(row=self._row_keys.index(selected), animate=False)
        self.flash(SORTED_BY_NAME if self.variables_by_name else SORTED_ORIGINAL)

    def _variables_read_only(self) -> None:
        """ADR 0005: no API changes one variable; resending the list destroys the secrets."""
        self.flash(VARIABLES_READ_ONLY, level="warning")

    def action_edit_item(self) -> None:
        if self.scope.view == "workflow":
            self._edit_workflow()
        elif self.scope.view == "variables":
            self._variables_read_only()

    def action_delete_item(self) -> None:
        scope = self.scope
        if scope.view == "variables":
            self._variables_read_only()
        elif scope.view == "triggers" and scope.pipeline:
            trigger = self.selected()
            if not isinstance(trigger, spec.Trigger):
                return
            pipeline = scope.pipeline
            pipe_obj = self.service.pipeline_objs.get(pipeline.name)
            if trigger.is_git:
                if self._can_write(pipe_obj, "pipeline") and pipe_obj is not None:
                    git_obj = pipe_obj
                    self._apply_spec(
                        lambda: spec.delete_git_trigger(git_obj, trigger.name),
                        lambda change: self._propose_pipeline(pipeline, change),
                    )
            elif self._can_write(pipe_obj, None):
                client, service = self.service.client, self.service
                change = spec.Change(None, [f"- trigger {trigger.event}"], "applied: - trigger")
                self._propose(
                    "DELETE /api/hermes/triggers/{event}/{oid}",
                    change,
                    lambda: client.delete_event_trigger(trigger.event, pipeline.id),
                    lambda: service.load_pipeline(pipeline),
                )

    def action_toggle_item(self) -> None:
        scope = self.scope
        if scope.view != "triggers" or scope.pipeline is None:
            return
        trigger = self.selected()
        if not isinstance(trigger, spec.Trigger):
            return
        if not trigger.is_git:
            self.flash("event triggers can only be deleted (d)", level="warning")
            return
        pipeline = scope.pipeline
        obj = self.service.pipeline_objs.get(pipeline.name)
        if self._can_write(obj, "pipeline") and obj is not None:
            self._apply_spec(
                lambda: spec.toggle_git_trigger(obj, trigger.name),
                lambda change: self._propose_pipeline(pipeline, change),
            )

    def _edit_workflow(self) -> None:
        pipeline = self.scope.pipeline
        obj = self.service.pipeline_objs.get(pipeline.name) if pipeline else None
        if pipeline is None or obj is None:
            return
        source = spec.workflow_source(obj)
        if not source.inline:
            self.flash(
                f"the steps live in git ({source.repo} {source.path}); edit them there",
                level="warning",
            )
            return
        if not self._can_write(obj, "pipeline"):
            return
        fd, name = tempfile.mkstemp(prefix="cftui-", suffix=".yaml")
        path = Path(name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(spec.to_yaml(obj))
            self.editor(path)
            edited = path.read_text(encoding="utf-8")
        finally:
            path.unlink(missing_ok=True)
        self._apply_spec(
            lambda: spec.edit_workflow(obj, edited),
            lambda change: self._propose_pipeline(pipeline, change),
        )

    def _run_editor(self, path: Path) -> None:
        command = os.environ.get("VISUAL") or os.environ.get("EDITOR") or "vi"
        with self.suspend():
            subprocess.run([*shlex.split(command), str(path)], check=False)  # noqa: S603

    def _save_filter(self, args: list[str]) -> None:
        key = filter_key(self.scope)
        if key is None:
            self.flash(FILTERABLE_HINT, level="warning")
            return
        text = " ".join(args).strip() or self.scope.filter.strip()
        if not text:
            self.flash(
                "no filter to save: type /text first, or :save-filter <text>", level="warning"
            )
            return
        self.filters.set(key, text)
        self.scopes[-1] = replace(self.scope, filter=text)
        self.render_view()
        self.flash(f"saved filter '{text}' for {label_for(key)}")

    def _clear_filter(self) -> None:
        key = filter_key(self.scope)
        if key is None:
            self.flash(FILTERABLE_HINT, level="warning")
            return
        if not self.filters.remove(key):
            self.flash(f"no saved filter for {label_for(key)}")
            return
        self.scopes[-1] = replace(self.scope, filter="")
        self.render_view()
        self.flash(f"removed the saved filter for {label_for(key)}")

    def _after_navigation(self) -> None:
        self.table.move_cursor(row=0, animate=False)
        source = self._source(self.scope)
        if source is not None:
            fresh = self.service.fresh(*source)
            if fresh.last_success is None or self.scope.view in ("builds", "steps"):
                self.refresh_source(self.scope)
        self._tick_counts()
        self.render_view()

    def selected(self) -> Any:
        table = self.table
        if not self._row_keys or table.row_count == 0:
            return None
        row = table.cursor_row
        return self._row_keys[row] if 0 <= row < len(self._row_keys) else None

    @on(DataTable.RowHighlighted, "#table")
    def _row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        scope = self.scope
        if scope.view != "builds" or scope.filter:
            return
        if event.cursor_row < len(self._row_keys) - 1:
            return
        pager = self.service.pager(scope.status, scope.pipeline.id if scope.pipeline else None)
        if pager.exhausted or not pager.items:
            return

        async def more() -> None:
            try:
                added = await pager.load_more()
            except ApiError as exc:
                self.flash(f"load more failed: {exc.reason}", level="error")
                return
            if added:
                self.render_view()
            elif pager.exhausted:
                self.flash("end of list")

        self.run_worker(more(), group="load-more", exclusive=True)

    @on(DataTable.RowSelected, "#table")
    def _row_selected(self, _event: DataTable.RowSelected) -> None:
        self.action_drill()

    def action_drill(self) -> None:
        item = self.selected()
        scope = self.scope
        if item is None:
            return
        if scope.view == "projects":
            self.push(Scope("pipelines", project=item))
        elif scope.view == "pipelines":
            self.push(Scope("pipeline", project=scope.project, pipeline=item))
        elif scope.view == "pipeline":
            self.action_open_section(SECTIONS.index(item) + 1)
        elif scope.view == "builds":
            self.push(replace(scope, view="steps", build=item, filter="", step=None))
        elif scope.view == "steps":
            self.push(replace(scope, view="logs", step=item.name, filter=""))

    def action_go_back(self) -> None:
        if self.scope.filter:
            self.scopes[-1] = replace(self.scope, filter="")
            self.render_view()
            return
        if len(self.scopes) > 1:
            self.scopes.pop()
            self.render_view()
            self._focus_view()

    def action_refresh_now(self) -> None:
        self.refresh_source(self.scope)
        self.render_view()

    def action_open_log(self) -> None:
        scope = self.scope
        build = self.selected() if scope.view == "builds" else scope.build
        if not isinstance(build, Build):
            self.flash("select a build first")
            return
        self.push(replace(scope, view="logs", build=build, step=None, filter=""))

    def action_open_view(self, name: str) -> None:
        self.run_command(name)

    # -- prompt -------------------------------------------------------------
    def action_open_prompt(self, mode: str) -> None:
        prompt = self.query_one("#prompt", Input)
        self.prompt_mode = mode
        prompt.value = ""
        prompt.placeholder = "command (e.g. builds failed)" if mode == ":" else "filter"
        prompt.add_class("-visible")
        prompt.focus()

    def _close_prompt(self) -> None:
        prompt = self.query_one("#prompt", Input)
        prompt.remove_class("-visible")
        self._focus_view(from_prompt=True)

    def on_key(self, event: Any) -> None:
        prompt = self.query_one("#prompt", Input)
        if event.key == "escape" and prompt.has_focus:
            event.stop()
            self._close_prompt()

    @on(Input.Changed, "#prompt")
    def _prompt_changed(self, event: Input.Changed) -> None:
        if self.prompt_mode == "/" and self.scope.view != "logs":
            self.scopes[-1] = replace(self.scope, filter=event.value)
            self.render_view()

    @on(Input.Submitted, "#prompt")
    def _prompt_submitted(self, event: Input.Submitted) -> None:
        value = event.value
        mode = self.prompt_mode
        self._close_prompt()
        if mode == ":":
            self.run_command(value)
        elif self.scope.view == "logs":
            self.search_log(value)
        else:
            self.scopes[-1] = replace(self.scope, filter=value)
            self.render_view()

    def search_log(self, needle: str) -> None:
        build = self.scope.build
        assembled = self.service.logs.get(build.id) if build else None
        if assembled is None or not needle:
            return
        lines = self.log_view.lines

        def work() -> list[int]:
            low = needle.lower()
            from cftui.logs.sanitize import plain

            return [i for i, line in enumerate(lines) if low in plain(line).lower()]

        async def run() -> None:
            import asyncio

            matches = await asyncio.to_thread(work)
            self.log_view.set_matches(matches)
            self.flash(f"/{needle}: {len(matches)} matches")

        self.run_worker(run(), group="log-search", exclusive=True)

    def run_command(self, text: str) -> None:
        parsed = commands.parse(text)
        if parsed.command is None:
            self.flash(parsed.error or "unknown command", level="warning")
            return
        command, args = parsed.command, parsed.args
        scope = self.scope
        if command.view == "quit":
            self.exit()
            return
        if command.view == "save-filter":
            self._save_filter(args)
            return
        if command.view == "read-write":
            self._enable_writes()
            return
        if command.view == "read-only":
            self._disable_writes()
            return
        if command.view in ("workflow", "triggers", "settings"):
            pipeline = self._target_pipeline()
            if pipeline is None:
                self.flash("open a pipeline first", level="warning")
                return
            self.push(Scope(command.view, project=scope.project, pipeline=pipeline))
            return
        if command.view == "variables":
            self.action_open_variables(from_command=True)
            return
        if command.view == "clear-filter":
            self._clear_filter()
            return
        if command.view == "projects":
            self.jump(Scope("projects", text_filter=" ".join(args)))
        elif command.view == "pipelines":
            self.jump(Scope("pipelines", project=scope.project, text_filter=" ".join(args)))
        elif command.view == "builds":
            status = None
            if args:
                status = STATUS_ARGS.get(args[0].lower())
                if status is None:
                    valid = ", ".join(STATUS_ARGS)
                    self.flash(f"unknown status '{args[0]}' (valid: {valid})", level="warning")
                    return
            self.jump(
                Scope("builds", project=scope.project, pipeline=scope.pipeline, status=status)
            )
        elif command.view in ("steps", "logs"):
            build = self.selected() if scope.view == "builds" else scope.build
            if not isinstance(build, Build):
                self.flash("select a build first", level="warning")
                return
            self.push(replace(scope, view=command.view, build=build, step=None, filter=""))
        else:
            self.push(replace(scope, view=command.view, filter=""))
