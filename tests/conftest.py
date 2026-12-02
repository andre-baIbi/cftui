"""Shared fixtures and steps. Steps are synchronous; async work runs on a per-scenario
event loop so a Textual app can stay alive across Given/When/Then steps."""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
from collections.abc import Coroutine, Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import pytest
from pytest_bdd import given, parsers, then, when
from textual.pilot import Pilot

from cftui.api.allowlist import Guard, ReadOnlyViolation
from cftui.api.audit import AuditLog
from cftui.api.client import CodefreshClient, make_http_client
from cftui.app import CfTui
from cftui.filters import SavedFilters
from cftui.redact import Redactor, setup_debug_log
from cftui.settings import WriteSettings
from cftui.store.service import DataService
from cftui.token import Secret
from cftui.views.modals import ConfirmScreen
from tests.fakes import BASE_TIME, KEY, FakeCodefresh


class FakeClock:
    def __init__(self, now: datetime | None = None) -> None:
        self.now = (now or BASE_TIME).astimezone()

    def __call__(self) -> datetime:
        return self.now

    def set(self, text: str) -> None:
        value = datetime.fromisoformat(text) if "T" in text else None
        if value is None:
            hh, mm, ss = (int(x) for x in text.split(":"))
            value = self.now.replace(hour=hh, minute=mm, second=ss)
        self.now = value


class World:
    """Everything one scenario needs, created lazily."""

    def __init__(self, tmp_path: Path) -> None:
        self.tmp_path = tmp_path
        self.loop = asyncio.new_event_loop()
        self.fake = FakeCodefresh()
        self.audit = AuditLog()
        self.guard = Guard()
        self.secret = Secret(KEY)
        self.redactor = Redactor([KEY])
        self.debug_log = tmp_path / "state" / "debug.log"
        self.logger = setup_debug_log(self.debug_log, self.redactor)
        self.sleeps: list[float] = []
        self.throttle_events: list[bool] = []
        self.clock = FakeClock()
        self.http = make_http_client(self.secret, self.audit, self.guard, self.fake.transport())

        async def sleep(seconds: float) -> None:
            self.sleeps.append(seconds)

        self.client = CodefreshClient(
            self.http, self.guard, sleep=sleep, on_throttle=self.throttle_events.append
        )
        self.service = DataService(self.client, clock=self.clock)
        self.app: CfTui | None = None
        self.pilot: Pilot[None] | None = None
        self._ctx: Any = None
        self.error: BaseException | None = None
        self.result: Any = None
        self.vars: dict[str, Any] = {}
        self.startup_warnings: list[str] = []
        self.palette: Any = None
        self.filters_path = tmp_path / "state" / "filters.json"
        self.write_settings = WriteSettings()
        self.editor_action: Any = None  # callable(Path) used as $EDITOR in tests
        self.edited_files: list[tuple[Path, int]] = []

    def run(self, coro: Coroutine[Any, Any, Any]) -> Any:
        return self.loop.run_until_complete(coro)

    def attempt(self, coro: Coroutine[Any, Any, Any]) -> Any:
        self.error = None
        try:
            self.result = self.run(coro)
        except Exception as exc:
            self.error = exc
        return self.result

    # -- app ----------------------------------------------------------------
    def start_app(self) -> CfTui:
        if self.app is None:
            self.app = CfTui(
                self.service,
                self.audit,
                key_id=KEY.split(".")[0],
                warnings=self.startup_warnings,
                palette=self.palette,
                filters=SavedFilters(self.filters_path),
                write_settings=self.write_settings,
                editor=self._editor,
                clock=self.clock,
                tick_s=3600,
            )
            self.client._on_throttle = self.app.set_throttled
            self._ctx = self.app.run_test(size=(140, 40))
            self.pilot = self.run(self._ctx.__aenter__())
            self.settle()
        return self.app

    def settle(self, rounds: int = 3) -> None:
        assert self.app is not None and self.pilot is not None
        if self.fake.holds:  # a held response keeps a worker busy: do not wait for it
            for _ in range(rounds * 2):
                self.run(self.pilot.pause(0.01))
            return
        for _ in range(rounds):
            self.run(self.pilot.pause())
            self.run(self.app.workers.wait_for_complete())
        self.run(self.pilot.pause())

    def press(self, *keys: str) -> None:
        assert self.pilot is not None
        self.run(self.pilot.press(*keys))
        self.settle()

    def command(self, text: str) -> None:
        self.start_app()
        self.press("colon", *list(text), "enter")

    def _editor(self, path: Path) -> None:
        self.edited_files.append((path, os.stat(path).st_mode & 0o777))
        if self.editor_action is not None:
            self.editor_action(path)

    def restart(self) -> CfTui:
        """Close the app and start a new one with the same files (a new cftui session)."""
        if self._ctx is not None:
            with contextlib.suppress(Exception):
                self.run(self._ctx.__aexit__(None, None, None))
        self.app = None
        self._ctx = None
        return self.start_app()

    def stop(self) -> None:
        if self._ctx is not None:
            with contextlib.suppress(Exception):
                self.run(self._ctx.__aexit__(None, None, None))
        self.run(self.http.aclose())
        self.loop.close()

    # -- reading the screen -------------------------------------------------
    def widget_text(self, selector: str) -> str:
        assert self.app is not None
        widget: Any = self.app.query_one(selector)
        content = widget.content
        return str(getattr(content, "plain", content))

    def table_rows(self) -> list[list[str]]:
        assert self.app is not None
        table = self.app.table
        rows = []
        for index in range(table.row_count):
            rows.append([str(getattr(c, "plain", c)) for c in table.get_row_at(index)])
        return rows

    def screen_text(self) -> str:
        assert self.app is not None
        return self.app.export_screenshot()


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    w = World(tmp_path)
    yield w
    w.stop()


def path_of(url: str) -> str:
    return re.sub(r"^https://[^/]+", "", url).split("?")[0]


# -- shared steps -------------------------------------------------------------
@given(parsers.parse('pipeline "{name}" exists'))
def _pipeline_exists(world: World, name: str) -> None:
    world.fake.add_pipeline(name)


@given(parsers.parse('pipeline "{name}" has a finished build "{build}"'))
def _finished_build(world: World, name: str, build: str) -> None:
    if not any(p["metadata"]["name"] == name for p in world.fake.pipelines):
        world.fake.add_pipeline(name)
    world.fake.add_build(build, name, "success")


@given(parsers.parse('pipeline "{name}" has a "{status}" build "{build}"'))
def _status_build(world: World, name: str, status: str, build: str) -> None:
    if not any(p["metadata"]["name"] == name for p in world.fake.pipelines):
        world.fake.add_pipeline(name)
    world.fake.add_build(build, name, status)


@given("the application is running")
@when("the application is running")
def _app_running(world: World) -> None:
    world.start_app()


@given(parsers.parse('I typed ":{text}"'))
@when(parsers.parse('I type ":{text}" and press enter'))
def _type_command(world: World, text: str) -> None:
    world.command(text)


@given(parsers.re(r'I pressed "(?P<key>[^"]+)"$'))
@when(parsers.re(r'I press "(?P<key>[^"]+)"$'))
def _press(world: World, key: str) -> None:
    world.start_app()
    world.press(key)


@then("no request is recorded")
def _no_request(world: World) -> None:
    baseline = world.vars.get("request_baseline", 0)
    assert len(world.fake.requests) == baseline, [str(r.url) for r in world.fake.requests]
    assert len(world.audit.sent()) == world.vars.get("audit_baseline", 0)


@then(parsers.parse('the flash message is "{text}"'))
def _flash_is(world: World, text: str) -> None:
    assert world.app is not None
    assert world.app.flash_text == text


@given(parsers.parse('I pressed "/" and typed "{text}"'))
@when(parsers.parse('I press "/" and type "{text}"'))
def _slash_type(world: World, text: str) -> None:
    world.start_app()
    world.press("slash", *list(text), "enter")


@then(parsers.parse('the table shows only "{name}"'))
def _table_only(world: World, name: str) -> None:
    assert [r[0] for r in world.table_rows()] == [name]


@given("the request count is noted")
def _note_count(world: World) -> None:
    world.vars["request_baseline"] = len(world.fake.requests)
    world.vars["audit_baseline"] = len(world.audit.sent())


# -- shared table / screen steps ------------------------------------------
@given(parsers.parse('the response to "{path}" is held'))
def hold(world: World, path: str) -> None:
    world.fake.hold(path)


@given(parsers.parse('the response to the steps of build "{name}" is held'))
def hold_steps(world: World, name: str) -> None:
    world.fake.hold(f"/api/workflow/{world.fake.build_id(name)}/context-revision")


@when(parsers.parse('the response to "{path}" is released'))
def release(world: World, path: str) -> None:
    world.fake.release(path)
    world.settle()


@when(parsers.parse('the response to the steps of build "{name}" is released'))
def release_steps(world: World, name: str) -> None:
    release(world, f"/api/workflow/{world.fake.build_id(name)}/context-revision")


@given(parsers.parse('"GET {path}" fails {times:d} times with status {status:d}'))
def fails(world: World, path: str, times: int, status: int) -> None:
    world.fake.fail(path, *([status] * times))


@given(parsers.parse('I opened the row "{name}"'))
@when(parsers.parse('I open the row "{name}"'))
def open_row(world: World, name: str) -> None:
    world.start_app()
    rows = [r[0] for r in world.table_rows()]
    world.press(*(["down"] * rows.index(name)), "enter")


def _columns(world: World) -> list[str]:
    assert world.app is not None
    return [str(c.label.plain) for c in world.app.table.columns.values()]


def _cell(world: World, row: str, column: str) -> str:
    index = _columns(world).index(column)
    for cells in world.table_rows():
        if cells[0] == row:
            return cells[index]
    raise AssertionError(f"row {row!r} not found in {world.table_rows()}")


@then(parsers.parse('the table columns are "{columns}"'))
def columns_are(world: World, columns: str) -> None:
    assert _columns(world) == [c.strip() for c in columns.split(",")]


@then(parsers.parse('the row "{row}" shows "{value}" in column "{column}"'))
def row_shows(world: World, row: str, value: str, column: str) -> None:
    assert _cell(world, row, column) == value


@then(parsers.parse('no row in column "{column}" contains "{text}"'))
def no_row_contains(world: World, column: str, text: str) -> None:
    index = _columns(world).index(column)
    rows = world.table_rows()
    assert rows
    assert all(text not in r[index] for r in rows), rows


@then(parsers.parse('the title shows "{text}"'))
def title_shows(world: World, text: str) -> None:
    assert text in world.widget_text("#title"), world.widget_text("#title")


@then(parsers.parse('the title does not show "{text}"'))
def title_not(world: World, text: str) -> None:
    assert text not in world.widget_text("#title"), world.widget_text("#title")


def _displayed(world: World, selector: str) -> bool:
    assert world.app is not None
    widget: Any = world.app.query_one(selector)
    return bool(widget.display)


@then(parsers.parse('the loading screen says "{text}"'))
def loading_says(world: World, text: str) -> None:
    assert _displayed(world, "#loading")
    assert world.widget_text("#loading-text") == text


@then("the loading screen is hidden")
def loading_hidden(world: World) -> None:
    assert not _displayed(world, "#loading")


@then("the table is hidden")
def table_hidden(world: World) -> None:
    assert not _displayed(world, "#table")


@then(parsers.parse("the table shows {count:d} rows"))
def table_rows(world: World, count: int) -> None:
    assert _displayed(world, "#table")
    assert len(world.table_rows()) == count


@given(parsers.parse('"GET {path}" returns {status:d}'))
def returns_status(world: World, path: str, status: int) -> None:
    world.fake.fail(path, status)


@then(parsers.parse('the header shows "{text}"'))
def header_shows(world: World, text: str) -> None:
    assert text in world.widget_text("#header"), world.widget_text("#header")


@then(parsers.parse('the "{view}" view is shown with its breadcrumb'))
def view_shown(world: World, view: str) -> None:
    app = world.start_app()
    assert app.scope.view == view
    crumbs = world.widget_text("#crumbs")
    assert crumbs.count("<") == len(app.scopes)


@when(parsers.parse("{seconds:d} seconds pass"))
def time_passes(world: World, seconds: int) -> None:
    assert world.app is not None
    world.clock.now = world.clock.now + timedelta(seconds=seconds)
    app = world.app

    async def tick() -> None:
        app._tick()  # one tick of the refresh loop at the new time

    world.run(tick())
    world.settle()


@then(parsers.parse('the flash message contains "{text}"'))
def flash_contains(world: World, text: str) -> None:
    assert world.app is not None and text in world.app.flash_text


@given(
    parsers.parse(
        'pipeline "{pipeline}" has a build "{build}" committed by "{who}" and run by "{by}"'
    )
)
def _build_by(world: World, pipeline: str, build: str, who: str, by: str) -> None:
    if not any(p["metadata"]["name"] == pipeline for p in world.fake.pipelines):
        world.fake.add_pipeline(pipeline)
    world.fake.add_build(build, pipeline, committer=who, executor=by)


# -- V2 shared steps -----------------------------------------------------------------
@given(parsers.parse('pipeline "{name}" has the variables "{text}"'))
def _pipeline_vars(world: World, name: str, text: str) -> None:
    world.fake.set_pipeline_variables(name, text)


@given(parsers.parse('project "{name}" has the variables "{text}"'))
def _project_vars(world: World, name: str, text: str) -> None:
    world.fake.set_project_variables(name, text)


@given("masked values are trusted to be kept by Codefresh")
def _trusted(world: World) -> None:
    world.write_settings = WriteSettings(masked_values_verified=True)
    if world.app is not None:
        world.app.write_settings = world.write_settings


@given("masked values are not yet trusted")
def _untrusted(world: World) -> None:
    world.write_settings = WriteSettings(masked_values_verified=False)
    if world.app is not None:
        world.app.write_settings = world.write_settings


@given(parsers.parse('pipeline "{name}" has a git trigger "{trigger}" on "{repo}"'))
def _git_trigger(world: World, name: str, trigger: str, repo: str) -> None:
    world.fake.add_git_trigger(name, trigger, repo)


@given(parsers.parse('pipeline "{name}" has a cron trigger "{expression}"'))
def _cron_trigger(world: World, name: str, expression: str) -> None:
    world.vars.setdefault("cron", {})[name] = world.fake.add_cron_trigger(name, expression)


@given(parsers.parse('pipeline "{name}" uses the YAML "{path}" from "{repo}" at "{revision}"'))
def _template(world: World, name: str, path: str, repo: str, revision: str) -> None:
    world.fake.set_template(name, path, repo, revision)


@given("write mode was enabled")
def _write_enabled(world: World) -> None:
    app = world.start_app()
    app.service.client.guard.write_enabled = True

    async def render() -> None:
        app.render_view()

    world.run(render())
    world.settle()


SECTION_KEYS = {"builds": "1", "workflow": "2", "triggers": "3", "variables": "4", "settings": "5"}


def _select_row(world: World, name: str) -> None:
    assert world.app is not None
    rows = [r[0] for r in world.table_rows()]
    assert name in rows, rows
    world.app.table.move_cursor(row=rows.index(name), animate=False)
    world.settle()


@given(parsers.parse('I opened the {section} of pipeline "{name}"'))
@when(parsers.parse('I open the {section} of pipeline "{name}"'))
def _open_section(world: World, section: str, name: str) -> None:
    project, _, short = name.partition("/")
    world.command("projects")
    open_row(world, project)
    open_row(world, short)
    world.press(SECTION_KEYS[section])


@given(parsers.parse('I opened the variables of project "{name}"'))
def _open_project_vars(world: World, name: str) -> None:
    world.command("projects")
    _select_row(world, name)
    world.press("v")


def _type(world: World, text: str) -> None:
    world.press(*["space" if ch == " " else ch for ch in text])


@when(parsers.parse('I add the variable "{key}" with value "{value}"'))
def _add_var(world: World, key: str, value: str) -> None:
    world.press("a")
    _type(world, key)
    world.press("tab")
    _type(world, value)
    world.press("ctrl+s")


@when(parsers.parse('I add the encrypted variable "{key}" with value "{value}"'))
def _add_secret(world: World, key: str, value: str) -> None:
    world.press("a")
    _type(world, key)
    world.press("tab")
    _type(world, value)
    world.press("tab", "space", "ctrl+s")


@when(parsers.parse('I change the variable "{key}" to "{value}"'))
def _change_var(world: World, key: str, value: str) -> None:
    _select_row(world, key)
    world.press("e")
    _type(world, value)
    world.press("ctrl+s")


@when(parsers.parse('I delete the variable "{key}"'))
def _delete_var(world: World, key: str) -> None:
    _select_row(world, key)
    world.press("d")


@when(parsers.parse('I press "{key}" on the row "{row}"'))
def _press_on_row(world: World, key: str, row: str) -> None:
    _select_row(world, row)
    world.press(key)


@when(parsers.parse('I answer "{answer}"'))
def _answer(world: World, answer: str) -> None:
    world.press(answer)


def _dialog(world: World) -> ConfirmScreen:
    assert world.app is not None
    screen = world.app.screen
    assert isinstance(screen, ConfirmScreen), f"no confirmation dialog (screen: {screen})"
    return screen


@then(parsers.parse('the confirmation dialog says "{text}"'))
def _dialog_says(world: World, text: str) -> None:
    assert text in _dialog(world).text, _dialog(world).text


@then(parsers.parse('the confirmation dialog does not contain "{text}"'))
def _dialog_not(world: World, text: str) -> None:
    assert text not in _dialog(world).text


@then("the write banner is hidden")
def _banner_hidden(world: World) -> None:
    assert world.app is not None
    assert not world.app.query_one("#rw-banner").display


@then(parsers.parse('the write banner says "{text}"'))
def _banner_says(world: World, text: str) -> None:
    assert world.app is not None
    assert world.app.query_one("#rw-banner").display
    assert world.widget_text("#rw-banner") == text


@then(parsers.re(r"write mode is (?P<state>on|off)"))
def _write_state(world: World, state: str) -> None:
    assert world.app is not None
    assert world.app.write_enabled is (state == "on")


@when(parsers.parse('any component asks the HTTP client to send "{method}" to "{path}"'))
def _send_any(world: World, method: str, path: str) -> None:
    world.start_app()
    body = {} if method in ("PUT", "PATCH") else None
    world.vars["requests_before"] = len(world.fake.requests)
    world.attempt(world.http.request(method, f"https://g.codefresh.io{path}", json=body))


@then(parsers.re(r"the request (?P<outcome>is sent|is refused before the network)$"))
def _outcome(world: World, outcome: str) -> None:
    sent = len(world.fake.requests) - world.vars.get("requests_before", 0)
    if outcome == "is sent":
        assert not isinstance(world.error, ReadOnlyViolation), world.error
        assert sent == 1
    else:
        assert isinstance(world.error, ReadOnlyViolation), world.error
        assert sent == 0


@then("the HTTP client raises a read-only violation error")
def _raises(world: World) -> None:
    assert isinstance(world.error, ReadOnlyViolation), world.error


@then("no bytes are written to the network")
def _no_writes(world: World) -> None:
    assert not [r for r in world.fake.requests if r.method != "GET"]


def _decoded(path: str, world: World) -> str:
    for name, project_id in [(p["projectName"], p["id"]) for p in world.fake.projects]:
        path = path.replace("{" + name + "}", project_id)
    return unquote(path)


@given(parsers.parse('"{method} {path}" fails once with status {status:d}'))
def _write_fails(world: World, method: str, path: str, status: int) -> None:
    world.fake.fail(f"{method} {_decoded(path, world)}", status)


@then(parsers.parse('exactly {count:d} {method} request was sent to "{path}"'))
def _count_method(world: World, count: int, method: str, path: str) -> None:
    decoded = _decoded(path, world)
    sent = [r for r in world.fake.requests if r.method == method and r.url.path == decoded]
    assert len(sent) == count


def _last_body(world: World, method: str, path: str) -> Any:
    bodies = world.fake.bodies(method, _decoded(path, world))
    assert bodies, f"no {method} to {path}"
    return bodies[-1]


def _vars_text(items: list[Any]) -> str:
    return ", ".join(f"{v['key']}={v['value']}" for v in items)


@then(parsers.parse('the last {method} to "{path}" has the variables "{text}"'))
def _last_vars(world: World, method: str, path: str, text: str) -> None:
    body = _last_body(world, method, path)
    items = body["spec"]["variables"] if method == "PUT" else body["variables"]
    assert _vars_text(items) == text, _vars_text(items)


@then(parsers.parse('the last PUT to "{path}" sends "{key}" encrypted with "{value}"'))
def _sends_secret(world: World, path: str, key: str, value: str) -> None:
    items = _last_body(world, "PUT", path)["spec"]["variables"]
    item = next(v for v in items if v["key"] == key)
    assert item == {"key": key, "value": value, "encrypted": True}


@then(parsers.parse('the last PUT to "{path}" has the trigger "{name}" disabled'))
def _trigger_disabled(world: World, path: str, name: str) -> None:
    triggers = _last_body(world, "PUT", path)["spec"]["triggers"]
    assert next(t for t in triggers if t["name"] == name)["disabled"] is True


@then(parsers.parse('the last PUT to "{path}" has no trigger "{name}"'))
def _trigger_gone(world: World, path: str, name: str) -> None:
    triggers = _last_body(world, "PUT", path)["spec"]["triggers"]
    assert all(t["name"] != name for t in triggers)


@then(parsers.parse('the last PUT to "{path}" has the step "{step}" with image "{image}"'))
def _step_image(world: World, path: str, step: str, image: str) -> None:
    assert _last_body(world, "PUT", path)["spec"]["steps"][step]["image"] == image


@then(parsers.parse('a DELETE request was sent for the cron trigger of "{name}"'))
def _hermes_deleted(world: World, name: str) -> None:
    event = world.vars["cron"][name]
    pid = world.fake.pipeline(name)["metadata"]["id"]
    sent = [r for r in world.fake.requests if r.method == "DELETE"]
    assert [r.url.path for r in sent] == [f"/api/hermes/triggers/{event}/{pid}"]


@then(parsers.parse('no request had the parameter "{param}"'))
def _no_param(world: World, param: str) -> None:
    assert all(param not in r.url.params for r in world.fake.requests)


@then(parsers.parse('the text "{text}" does not appear on the screen'))
def _not_on_screen(world: World, text: str) -> None:
    assert text not in world.screen_text()


@then(parsers.parse('the text "{text}" does not appear in the debug log file'))
def _not_in_log(world: World, text: str) -> None:
    for handler in world.logger.handlers:
        handler.flush()
    assert text not in world.debug_log.read_text()


@then(parsers.parse('the log view shows "{text}"'))
def _log_shows(world: World, text: str) -> None:
    assert world.app is not None
    lines = world.app.log_view.lines
    assert any(text in line for line in lines), lines[:12]


@given(parsers.parse("the editor will {edit}"))
def _editor_plan(world: World, edit: str) -> None:
    if edit == "not change the file":
        world.editor_action = lambda path: None
        return
    if m := re.fullmatch(r'write "(.*)"', edit):
        content = m.group(1)
        world.editor_action = lambda path: path.write_text(content)
        return
    m = re.fullmatch(r'replace "(.*)" with "(.*)"', edit)
    assert m, edit
    old, new = m.group(1), m.group(2)

    def replace(path: Path) -> None:
        text = path.read_text()
        assert old in text, text
        path.write_text(text.replace(old, new))

    world.editor_action = replace


@then("the editor received a file with mode 0600")
def _editor_mode(world: World) -> None:
    assert world.edited_files and world.edited_files[-1][1] == 0o600


@then("the edited file no longer exists")
def _edited_gone(world: World) -> None:
    assert not world.edited_files[-1][0].exists()


@then(parsers.re(r'the table shows the rows "(?P<rows>[^"]*)"'))
def _rows_are(world: World, rows: str) -> None:
    expected = [r.strip() for r in rows.split(",") if r.strip()]
    assert [r[0] for r in world.table_rows()] == expected
