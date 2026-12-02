from __future__ import annotations

import json
import os

from pytest_bdd import given, parsers, scenarios, then, when

from tests.conftest import World

scenarios("saved_filters.feature")


def _saved(world: World) -> dict[str, str]:
    if not world.filters_path.exists():
        return {}
    return dict(json.loads(world.filters_path.read_text())["filters"])


@when("the application restarts")
def restart(world: World) -> None:
    world.restart()


@then(parsers.re(r'the table shows the rows "(?P<rows>[^"]*)"'))
def rows_are(world: World, rows: str) -> None:
    expected = [r.strip() for r in rows.split(",") if r.strip()]
    assert [r[0] for r in world.table_rows()] == expected


@then(parsers.parse('the saved filter for "{key}" is "{text}"'))
def saved_is(world: World, key: str, text: str) -> None:
    assert _saved(world).get(key) == text, _saved(world)


@then(parsers.parse('there is no saved filter for "{key}"'))
def saved_absent(world: World, key: str) -> None:
    assert key not in _saved(world)


@then("no saved filters file exists")
def no_file(world: World) -> None:
    assert not world.filters_path.exists()


@then("the saved filters file has mode 0600")
def file_mode(world: World) -> None:
    assert os.stat(world.filters_path).st_mode & 0o777 == 0o600


@given(parsers.parse('the saved filters file contains "{text}"'))
def corrupt(world: World, text: str) -> None:
    world.filters_path.parent.mkdir(parents=True, exist_ok=True)
    world.filters_path.write_text(text)
