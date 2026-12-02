from __future__ import annotations

from datetime import timedelta

from pytest_bdd import given, parsers, scenarios, then, when

from tests.conftest import World

scenarios("views.feature")


def _columns(world: World) -> list[str]:
    assert world.app is not None
    return [str(c.label.plain) for c in world.app.table.columns.values()]


@when(parsers.parse('the application attempts a blocked request to "{path}"'))
def blocked_request(world: World, path: str) -> None:
    world.attempt(world.http.get(f"https://g.codefresh.io{path}"))
    assert world.error is not None
    world.settle()


@then(parsers.parse('the first row of the table shows "{value}" in column "{column}"'))
def first_row_shows(world: World, value: str, column: str) -> None:
    assert world.table_rows()[0][_columns(world).index(column)] == value


@then(parsers.parse('a row shows "{path}" with status "{status}"'))
def row_with_status(world: World, path: str, status: str) -> None:
    cols = _columns(world)
    assert any(
        r[cols.index("PATH")] == path and r[cols.index("STATUS")] == status
        for r in world.table_rows()
    ), world.table_rows()


@then(parsers.parse('no cell of the table contains "{text}"'))
def no_cell(world: World, text: str) -> None:
    assert all(text not in cell for row in world.table_rows() for cell in row)


@given("the row count is noted")
def note_rows(world: World) -> None:
    world.vars["rows"] = len(world.table_rows())


@then(parsers.parse("the table has {count:d} more row"))
def more_rows(world: World, count: int) -> None:
    assert len(world.table_rows()) == world.vars["rows"] + count


@given(parsers.parse('the API holds {count:d} builds of pipeline "{pipeline}"'))
def many_builds(world: World, count: int, pipeline: str) -> None:
    world.fake.add_pipeline(pipeline)
    for i in range(count):
        world.fake.add_build(f"n{i}", pipeline, minutes_ago=10 + i)


@given(parsers.parse("the table shows {count:d} rows"))
def given_rows(world: World, count: int) -> None:
    assert len(world.table_rows()) == count


@then(
    parsers.parse(
        'exactly {count:d} requests were sent to "{path}" with "{param}" values "{values}"'
    )
)
def requests_with(world: World, count: int, path: str, param: str, values: str) -> None:
    sent = world.fake.sent(path)
    assert len(sent) == count
    assert [r.url.params.get(param) for r in sent] == [v.strip() for v in values.split(",")]


@given(parsers.parse('"GET {path}" returns {status:d} once and then holds the next response'))
def once_then_hold(world: World, path: str, status: int) -> None:
    world.fake.fail(path, status)
    world.fake.hold(path)


@then(parsers.parse('the header does not show "{text}"'))
def header_not(world: World, text: str) -> None:
    assert text not in world.widget_text("#header")


@given(parsers.parse('the application starts with the warning "{text}"'))
def start_with_warning(world: World, text: str) -> None:
    world.startup_warnings = [text]
    world.start_app()


@then(parsers.parse('the flash message contains "{text}"'))
def flash_contains(world: World, text: str) -> None:
    assert world.app is not None and text in world.app.flash_text


@then("the application has exited")
def exited(world: World) -> None:
    assert world.app is not None
    assert world.app._exit, "app.exit() was not called"


def _path(world: World, path: str) -> str:
    return path.replace("{b1}", world.fake.build_id("b1"))


@given(parsers.parse('the request count to "{path}" is noted'))
def note_path(world: World, path: str) -> None:
    world.vars["path_baseline"] = len(world.fake.sent(_path(world, path)))


@when(parsers.parse("{seconds:d} seconds pass"))
def time_passes(world: World, seconds: int) -> None:
    assert world.app is not None
    world.clock.now = world.clock.now + timedelta(seconds=seconds)
    app = world.app

    async def tick() -> None:
        app._tick()  # one tick of the refresh loop at the new time

    world.run(tick())
    world.settle()


@then(parsers.parse('{count:d} new requests were sent to "{path}"'))
@then(parsers.parse('{count:d} new request was sent to "{path}"'))
def new_requests(world: World, count: int, path: str) -> None:
    assert len(world.fake.sent(_path(world, path))) - world.vars["path_baseline"] == count


@given(parsers.parse('pipeline "{pipeline}" has a build "{build}" with a log of {lines:d} lines'))
def long_log(world: World, pipeline: str, build: str, lines: int) -> None:
    world.fake.add_pipeline(pipeline)
    world.fake.add_build(
        build, pipeline, steps=[("build", "success", [f"line {i}" for i in range(lines)])]
    )


@then("the log is scrolled to the bottom")
def log_bottom(world: World) -> None:
    assert world.app is not None
    view = world.app.log_view
    assert view.max_scroll_y > 0
    assert view.scroll_offset.y == view.max_scroll_y


@then("the log is scrolled to the top")
def log_top(world: World) -> None:
    assert world.app is not None
    assert world.app.log_view.scroll_offset.y == 0


@then(parsers.re(r'the table shows the rows "(?P<rows>[^"]*)"'))
def rows_are(world: World, rows: str) -> None:
    expected = [r.strip() for r in rows.split(",") if r.strip()]
    assert [r[0] for r in world.table_rows()] == expected
