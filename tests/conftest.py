"""Shared fixtures and steps. Steps are synchronous; async work runs on a per-scenario
event loop so a Textual app can stay alive across Given/When/Then steps."""

from __future__ import annotations

import asyncio
import contextlib
import re
from collections.abc import Coroutine, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, parsers, then, when
from textual.pilot import Pilot

from cftui.api.allowlist import Guard
from cftui.api.audit import AuditLog
from cftui.api.client import CodefreshClient, make_http_client
from cftui.app import CfTui
from cftui.redact import Redactor, setup_debug_log
from cftui.store.service import DataService
from cftui.token import Secret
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
