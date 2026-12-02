from __future__ import annotations

from typing import Any

from pytest_bdd import given, parsers, scenarios, then, when

from tests.conftest import World

scenarios("tables.feature")


def _tags(text: str) -> list[str]:
    return [t.strip() for t in text.split(",") if t.strip()]


@given(parsers.parse('project "{name}" has the tags "{tags}"'))
def project_tags(world: World, name: str, tags: str) -> None:
    world.fake.add_project(name, _tags(tags))


@given(parsers.parse('project "{name}" has no tags'))
def project_no_tags(world: World, name: str) -> None:
    world.fake.add_project(name, [])


@given(parsers.parse('pipeline "{name}" has the tags "{tags}"'))
def pipeline_tags(world: World, name: str, tags: str) -> None:
    world.fake.add_pipeline(name, tags=_tags(tags))


@given(parsers.parse('pipeline "{name}" has no tags'))
def pipeline_no_tags(world: World, name: str) -> None:
    world.fake.add_pipeline(name, tags=[])


@given(parsers.parse('project "{project}" has {count:d} pipelines with long names'))
def many_long(world: World, project: str, count: int) -> None:
    names = [f"pipeline-with-a-long-descriptive-name-number-{i:02d}" for i in range(count)]
    for name in names:
        world.fake.add_pipeline(f"{project}/{name}")
    world.vars["names"] = sorted(names)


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


@then("every visible row shows its complete pipeline name")
def complete_names(world: World) -> None:
    assert world.app is not None
    table = world.app.table
    names: list[str] = world.vars["names"]
    visible = min(len(names), table.size.height - 1)
    assert visible > 10
    for y in range(1, visible + 1):
        line = table.render_line(y).text
        assert names[y - 1] in line, (y, line)
