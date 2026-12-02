"""k9s-style Textual application. Every view is read-only."""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Awaitable, Callable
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

from cftui import commands
from cftui.api.allowlist import ReadOnlyViolation
from cftui.api.audit import AuditLog, CallRecord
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
    ("?", "this help"),
    ("ctrl+c", "quit"),
)

RESOURCE_VIEWS = frozenset({"projects", "pipelines", "builds", "steps"})
LOADING_NOUNS = {
    "projects": "projects",
    "pipelines": "pipelines",
    "builds": "builds",
    "steps": "steps",
    "logs": "log",
}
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

    @property
    def title(self) -> str:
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
            return self.pipeline.name.split("/")[-1] if self.pipeline else "builds"
        if self.view == "steps":
            return self.build.short_sha if self.build else "steps"
        if self.view == "logs":
            return self.step or "logs"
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
    Screen { background: $background; }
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
    ) -> None:
        super().__init__()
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
        header.append(" [RO] ", style=f"bold {self.palette.background} on {self.palette.accent}")
        if self.throttled:
            header.append(
                " throttled ", style=f"bold {self.palette.background} on {self.palette.warning}"
            )
        header.append(f"  {last_text}   ?:help  ::cmd  /:filter")
        self.query_one("#header", Static).update(header)

        title = f"─ {self.scope.title}"
        if self.scope.view in RESOURCE_VIEWS and self.load_state(self.scope) is None:
            title += f"[{len(self._row_keys)}]"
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
        is_log = scope.view == "logs"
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
        if not from_prompt and self.query_one("#prompt", Input).has_focus:
            return
        pane = self.query_one("#loading", LoadingPane)
        if pane.display:
            target: Any = pane
        elif self.scope.view == "logs":
            target = self.log_view
        else:
            target = self.table
        # Always request focus: an earlier request may still be pending (focus is applied
        # later), and the last request must win.
        target.focus(scroll_visible=False)

    def _render_log(self, scope: Scope) -> None:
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
            self.push(Scope("builds", project=scope.project, pipeline=item))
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
