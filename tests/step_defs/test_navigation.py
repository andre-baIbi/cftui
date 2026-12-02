from __future__ import annotations

import re

from pytest_bdd import given, parsers, scenarios, then

from cftui import commands
from tests.conftest import World

scenarios("navigation.feature")


@given("the request count is noted")
def note_count(world: World) -> None:
    world.vars["request_baseline"] = len(world.fake.requests)
    world.vars["audit_baseline"] = len(world.audit.sent())


@then(parsers.parse('the "{view}" view is shown with its breadcrumb'))
def view_shown(world: World, view: str) -> None:
    app = world.start_app()
    assert app.scope.view == view
    crumbs = world.widget_text("#crumbs")
    assert crumbs.count("<") == len(app.scopes)


@then(parsers.parse('the breadcrumb is "{text}"'))
def breadcrumb_is(world: World, text: str) -> None:
    sha = world.fake.builds[0]["revision"][:7]
    assert world.widget_text("#crumbs").strip() == text.replace("b1sha", sha)


@then(parsers.parse('the last request to "{path}" has "{pair}"'))
def last_request_has(world: World, path: str, pair: str) -> None:
    key, value = pair.split("=")
    request = world.fake.sent(path)[-1]
    assert request.url.params.get(key) == value


@then(parsers.parse('every full name matches "{pattern}"'))
def names_match(pattern: str) -> None:
    assert all(re.fullmatch(pattern, c.name) for c in commands.COMMANDS)


@then(parsers.parse('every alias matches "{pattern}"'))
def aliases_match(pattern: str) -> None:
    assert all(re.fullmatch(pattern, c.alias) for c in commands.COMMANDS)


@then("no alias equals any full name")
def alias_not_name() -> None:
    names = {c.name for c in commands.COMMANDS}
    assert not names & {c.alias for c in commands.COMMANDS}


@then("no two commands share a name or an alias")
def unique() -> None:
    words = [w for c in commands.COMMANDS for w in (c.name, c.alias)]
    assert len(words) == len(set(words))


@then(parsers.parse('the help view lists every command as "name (alias)"'))
def help_lists(world: World) -> None:
    world.command("help")
    text = "\n".join(" ".join(r) for r in world.table_rows())
    for command in commands.COMMANDS:
        assert f":{command.name} ({command.alias})" in text
