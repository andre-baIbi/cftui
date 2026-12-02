from __future__ import annotations

import re

from pytest_bdd import parsers, scenarios, then, when

from cftui import commands
from cftui.api.allowlist import ReadOnlyViolation
from cftui.app import CfTui, ResourceTable
from tests.conftest import World

scenarios("read_only.feature")

MUTATING = re.compile(r"rebuild|pending-approval|/run/|terminate|/api/builds/[0-9a-f]{24}/$")


@when(parsers.parse('the application attempts "{method}" "{url}"'))
def attempt(world: World, method: str, url: str) -> None:
    world.vars["url"] = url
    world.attempt(world.http.request(method, url))


@when(parsers.parse('the application builds the request "GET {path}?{param}=true"'))
def build_request(world: World, path: str, param: str) -> None:
    world.attempt(world.http.get(f"https://g.codefresh.io{path}", params={param: "true"}))


@then(parsers.re(r"the request (?P<outcome>is sent|is refused before the network)"))
def request_outcome(world: World, outcome: str) -> None:
    if outcome == "is sent":
        assert world.error is None, world.error
        assert len(world.fake.requests) == 1
    else:
        assert isinstance(world.error, ReadOnlyViolation), world.error
        assert world.fake.requests == []


@then(parsers.parse('the API call log shows "{line}" with outcome "{outcome}"'))
def audit_line(world: World, line: str, outcome: str) -> None:
    record = list(world.audit)[-1]
    assert record.line == line
    assert record.outcome == outcome


@then(parsers.parse('the API call log shows reason "{reason}"'))
def audit_reason(world: World, reason: str) -> None:
    record = list(world.audit)[-1]
    assert record.outcome == "blocked"
    assert record.reason == reason


@when("I press every bound key in the builds view")
def press_every_key(world: World) -> None:
    app = world.start_app()
    keys: list[str] = []
    for bindings in (ResourceTable.BINDINGS, CfTui.BINDINGS, app.table._bindings.key_to_bindings):
        for binding in bindings:
            key = binding if isinstance(binding, str) else binding.key
            for single in key.split(","):
                if single not in ("ctrl+c",) and single not in keys:
                    keys.append(single)
    world.vars["pressed"] = keys
    for key in keys:
        world.press(key)
        if app.query_one("#prompt").has_focus:
            world.press("escape")
        while app.scope.view != "builds" and len(app.scopes) > 1:
            world.press("escape")
        if app.scope.view != "builds":
            world.command("builds")


@when("I run every registered colon command")
def run_every_command(world: World) -> None:
    for command in commands.COMMANDS:
        if command.view == "quit":
            continue
        for word in (command.name, command.alias):
            world.command(word)
            world.press("escape")


@then("no request to a mutating endpoint is recorded")
def no_mutation(world: World) -> None:
    assert len(world.vars["pressed"]) > 5
    for request in world.fake.requests:
        assert not MUTATING.search(request.url.path), request.url
    for record in world.audit:
        assert record.outcome != "blocked", record


@then("every recorded request is a GET")
def only_get(world: World) -> None:
    assert world.fake.requests
    assert {r.method for r in world.fake.requests} == {"GET"}


@then("the help view lists no restart, run, terminate, approve or deny action")
def help_has_no_mutation(world: World) -> None:
    world.command("help")
    text = " ".join(" ".join(row) for row in world.table_rows()).lower()
    assert "quit" in text
    for word in ("restart", "rebuild", "run", "terminate", "approve", "deny", "trigger"):
        assert not re.search(rf"\b{word}\b", text), word


@when(parsers.parse('any component asks the HTTP client to send "{method}"'))
def send_method(world: World, method: str) -> None:
    world.start_app()
    world.attempt(world.http.request(method, "https://g.codefresh.io/api/user"))
    world.settle()


@then("the HTTP client raises a read-only violation error")
def raises_violation(world: World) -> None:
    assert isinstance(world.error, ReadOnlyViolation)


@then("no bytes are written to the network")
def no_network(world: World) -> None:
    assert not [r for r in world.fake.requests if r.method != "GET"]


@then("the violation is shown in the status bar")
def violation_shown(world: World) -> None:
    assert "read-only violation" in world.widget_text("#flash")
