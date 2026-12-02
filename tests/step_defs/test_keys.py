from __future__ import annotations

import os
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from cftui import __main__ as entry
from cftui import commands
from cftui.api.errors import ApiError
from cftui.redact import write_crash_report
from cftui.token import TokenError, load_token
from tests.conftest import World
from tests.fakes import KEY, LOG_HOST

scenarios("keys.feature")


@given(parsers.parse('the API key "{key}" is configured'))
def key_configured(world: World, key: str) -> None:
    assert world.secret.reveal() == key


# -- KEY-001 ------------------------------------------------------------------
@when("I open every view including help, who-am-i and api-calls")
def open_every_view(world: World) -> None:
    world.command("builds")
    world.press("down")
    world.press("up")
    world.vars["screens"] = [world.screen_text()]
    for command in commands.COMMANDS:
        if command.view == "quit":
            continue
        if command.view in ("steps", "logs"):
            world.command("builds")
        world.command(command.name)
        world.vars["screens"].append(world.screen_text())


@when("a component writes request headers to the debug log")
def log_headers(world: World) -> None:
    world.logger.info("request headers: %s", {"Authorization": KEY, "Accept": "*/*"})
    world.logger.info("raw key %s", KEY)


@when(parsers.parse('"GET /api/workflow" fails with status {status:d}'))
def workflow_fails(world: World, status: int) -> None:
    world.fake.fail("/api/workflow", status, status, status)
    world.attempt(world.client.list_builds())
    assert isinstance(world.error, ApiError)
    world.command("builds")
    world.vars["screens"].append(world.screen_text())


@then(parsers.parse('the text "{text}" does not appear on any rendered screen'))
def not_on_screen(world: World, text: str) -> None:
    assert len(world.vars["screens"]) >= 9
    for screen in world.vars["screens"]:
        assert text not in screen


@then(parsers.parse('the text "{text}" does not appear in the debug log file'))
def not_in_debug_log(world: World, text: str) -> None:
    for handler in world.logger.handlers:
        handler.flush()
    content = world.debug_log.read_text()
    assert content.strip(), "debug log should not be empty"
    assert text not in content
    assert os.stat(world.debug_log).st_mode & 0o777 == 0o600


@then(parsers.parse('the text "{text}" does not appear in the error message'))
def not_in_error(world: World, text: str) -> None:
    assert world.error is not None
    assert text not in str(world.error)
    assert text not in world.widget_text("#title")


# -- KEY-002 ------------------------------------------------------------------
@when(parsers.parse('I start the application with the arguments "{args}"'))
def start_with_args(world: World, args: str, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        entry.main(args.split())
    world.vars["exit"] = exc.value.code
    captured = capsys.readouterr()
    world.vars["output"] = captured.out + captured.err


@then("the application exits with a non-zero code")
def non_zero(world: World) -> None:
    assert world.vars["exit"] not in (0, None)


@then("the message says the key must come from the token file")
def key_from_file(world: World) -> None:
    assert "must come from the token file" in world.vars["output"]


@then(parsers.parse('the text "{text}" does not appear in the output'))
def not_in_output(world: World, text: str) -> None:
    assert text not in world.vars["output"]


# -- KEY-004 ------------------------------------------------------------------
@given(parsers.parse('the HTTP double raises an unexpected exception during "GET {path}"'))
def unexpected(world: World, path: str) -> None:
    world.fake.fail(path, "unexpected")


@when("the client lists builds")
def client_lists_builds(world: World) -> None:
    world.attempt(world.client.list_builds())
    assert world.error is not None


@when("the application writes its crash report")
def crash_report(world: World) -> None:
    exc = world.error
    assert exc is not None
    path = write_crash_report(
        world.tmp_path / "state", type(exc), exc, exc.__traceback__, world.redactor
    )
    world.vars["crash"] = path.read_text()
    assert os.stat(path).st_mode & 0o777 == 0o600


@then(parsers.parse('the crash report contains "{text}"'))
def crash_contains(world: World, text: str) -> None:
    assert text in world.vars["crash"]


@then(parsers.parse('the crash report does not contain "{text}"'))
def crash_not_contains(world: World, text: str) -> None:
    assert text not in world.vars["crash"]


# -- KEY-005 / KEY-009 --------------------------------------------------------
@given(parsers.parse('its signed log URL has the query "{query}"'))
def signed_query(world: World, query: str) -> None:
    world.fake.set_log("b2", [("build", "success", ["ok"])], query=query)


@when(parsers.parse('the client loads the full log of build "{name}"'))
def load_full_log(world: World, name: str) -> None:
    build = world.run(world.client.get_build(world.fake.build_id(name)))
    world.result = world.run(world.service.load_log(build))
    world.vars["log_url"] = world.fake.progress[build.progress_id]["location"]["url"]


@when("a component writes the signed log URL to the debug log")
def log_signed_url(world: World) -> None:
    world.logger.info("fetching %s", world.vars["log_url"])


@then(parsers.parse('the API call log shows "{line}" without its query string'))
def audit_no_query(world: World, line: str) -> None:
    assert any(r.line == line for r in world.audit)
    assert all("?" not in r.label and "SIG" not in r.label for r in world.audit)


@then(parsers.parse('every request to "{host}" carried the API key'))
def api_has_key(world: World, host: str) -> None:
    api = [r for r in world.fake.requests if r.url.host == host]
    assert api
    assert all(r.headers.get("Authorization") == KEY for r in api)


@then(parsers.parse('the request to "{host}" has no "{header}" header'))
def log_host_no_auth(world: World, host: str, header: str) -> None:
    hits = [r for r in world.fake.requests if r.url.host == host]
    assert hits and host == LOG_HOST
    assert all(header not in r.headers for r in hits)


# -- KEY-010 ------------------------------------------------------------------
CONTENTS = {
    "the key followed by CRLF": KEY + "\r\n",
    "a UTF-8 BOM and the key": "﻿" + KEY,
    "an empty string": "",
    "the key": KEY,
    "two keys on two lines": KEY + "\n" + KEY,
}


@given(parsers.parse('the token file contains {content} with mode "{mode}" on filesystem "{fs}"'))
def token_file(world: World, content: str, mode: str, fs: str) -> None:
    path = world.tmp_path / "token"
    path.write_bytes(CONTENTS[content].encode("utf-8"))
    os.chmod(path, int(mode, 8))
    world.vars["token_path"] = path
    world.vars["fs"] = fs


@when("the token file is loaded")
def load_file(world: World) -> None:
    path: Path = world.vars["token_path"]
    try:
        world.result = load_token(path, fs_type=lambda _p: world.vars["fs"])
        world.error = None
    except TokenError as exc:
        world.error = exc


@then(parsers.parse("loading {result}"))
def loading_result(world: World, result: str) -> None:
    if result.startswith("fails with"):
        expected = result.split('"')[1]
        assert isinstance(world.error, TokenError)
        assert expected in str(world.error)
        assert "SECRETVALUE" not in str(world.error)
        return
    assert world.error is None, world.error
    assert world.result.secret.reveal() == KEY
    assert repr(world.result.secret) == "Secret([REDACTED])"
    if "warning" in result:
        expected = result.split('"')[1]
        assert any(expected in w for w in world.result.warnings)
    else:
        assert world.result.warnings == []


# -- KEY-011 ------------------------------------------------------------------
@given("the token file path points to a file that does not exist")
def missing_token(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CFTUI_TOKEN_FILE", str(world.tmp_path / "nope" / "token"))
    monkeypatch.setenv("XDG_STATE_HOME", str(world.tmp_path / "state-home"))


@given("CFTUI_TOKEN_FILE points to a valid token file")
def valid_token(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    path = world.tmp_path / "token"
    path.write_text(KEY + "\n")
    os.chmod(path, 0o600)
    monkeypatch.setenv("CFTUI_TOKEN_FILE", str(path))
    monkeypatch.setenv("XDG_STATE_HOME", str(world.tmp_path / "state-home"))
    monkeypatch.setattr(entry, "detect_fs_type", lambda _p: "ext4", raising=False)


@when("I start the application without arguments")
def start_plain(
    world: World, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import sys as _sys

    from cftui.app import CfTui

    started: dict[str, object] = {}

    def fake_run(self: CfTui) -> None:
        started["key_id"] = self.key_id
        started["warnings"] = self.startup_warnings

    monkeypatch.setattr(CfTui, "run", fake_run)
    hook = _sys.excepthook
    try:
        world.vars["exit"] = entry.main([])
    finally:
        _sys.excepthook = hook
    world.vars["started"] = started
    captured = capsys.readouterr()
    world.vars["output"] = captured.out + captured.err


@then(parsers.parse("the application exits with code {code:d}"))
def exit_code(world: World, code: int) -> None:
    assert world.vars["exit"] == code


@then(parsers.parse('the message says "{text}"'))
def message_says(world: World, text: str) -> None:
    assert text in world.vars["output"], world.vars["output"]


@then(parsers.parse('the application starts with the key ID "{key_id}"'))
def starts_with_key(world: World, key_id: str) -> None:
    assert world.vars["exit"] == 0
    assert world.vars["started"]["key_id"] == key_id


@then("the debug log file exists with mode 0600")
def debug_log_mode(world: World) -> None:
    path = world.tmp_path / "state-home" / "cftui" / "debug.log"
    assert path.exists(), list((world.tmp_path / "state-home").rglob("*"))
    assert os.stat(path).st_mode & 0o777 == 0o600
