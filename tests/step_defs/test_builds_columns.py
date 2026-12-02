from __future__ import annotations

from datetime import datetime

from pytest_bdd import given, parsers, scenarios, then, when

from cftui.api.models import Build, fmt_date
from tests.conftest import World

scenarios("builds_columns.feature")


def _ensure_pipeline(world: World, name: str) -> None:
    if not any(p["metadata"]["name"] == name for p in world.fake.pipelines):
        world.fake.add_pipeline(name)


@given(
    parsers.parse(
        'pipeline "{pipeline}" has a build "{build}" committed by "{who}" and run by "{by}"'
    )
)
def build_by(world: World, pipeline: str, build: str, who: str, by: str) -> None:
    _ensure_pipeline(world, pipeline)
    world.fake.add_build(build, pipeline, committer=who, executor=by)


@given(
    parsers.parse(
        'pipeline "{pipeline}" has a build "{build}" created at "{created}" by "{who}" and "{by}"'
    )
)
def build_at(world: World, pipeline: str, build: str, created: str, who: str, by: str) -> None:
    _ensure_pipeline(world, pipeline)
    world.fake.add_build(
        build, pipeline, created=datetime.fromisoformat(created), committer=who, executor=by
    )


def _build_row(world: World, build: str) -> list[str]:
    sha = world.fake.short_sha(build)
    for row in world.table_rows():
        if sha in row:
            return row
    raise AssertionError(f"build {build} ({sha}) not in {world.table_rows()}")


@then(parsers.parse('the build row "{build}" shows "{value}" in column "{column}"'))
def build_row_shows(world: World, build: str, value: str, column: str) -> None:
    assert world.app is not None
    columns = [str(c.label.plain) for c in world.app.table.columns.values()]
    assert _build_row(world, build)[columns.index(column)] == value


@then(parsers.parse('the table shows only the build "{build}"'))
def only_build(world: World, build: str) -> None:
    rows = world.table_rows()
    assert len(rows) == 1, rows
    assert world.fake.short_sha(build) in rows[0]


# -- decision table ------------------------------------------------------------
@given(parsers.parse("a build response with the fields {fields}"))
def response_fields(world: World, fields: str) -> None:
    data: dict[str, str] = {"id": "x", "status": "success"}
    if fields != "(none)":
        for pair in fields.split(","):
            key, _, value = pair.strip().partition("=")
            data[key] = value
    world.vars["data"] = data


@when("the build is parsed")
def parse_build(world: World) -> None:
    world.result = Build.parse(world.vars["data"])


@then(parsers.parse('its committer is "{value}"'))
def committer_is(world: World, value: str) -> None:
    assert world.result.committer == value


@then(parsers.parse('its executor is "{value}"'))
def executor_is(world: World, value: str) -> None:
    assert world.result.executor == value


# -- boundary values -----------------------------------------------------------
@given(parsers.parse('the clock is "{stamp}"'))
def clock_is(world: World, stamp: str) -> None:
    world.clock.set(stamp)


@when(parsers.parse('a build created at "{created}" is shown'))
def shown_at(world: World, created: str) -> None:
    world.result = fmt_date(datetime.fromisoformat(created.replace("Z", "+00:00")), world.clock())


@when("a build without a creation time is shown")
def shown_without(world: World) -> None:
    world.result = fmt_date(None, world.clock())


@then(parsers.parse('its date is "{text}"'))
def date_is(world: World, text: str) -> None:
    assert world.result == text


@then(parsers.parse('the rendered header line shows "{first}" and "{second}"'))
def header_line(world: World, first: str, second: str) -> None:
    assert world.app is not None
    line = world.app.table.render_line(0).text
    assert first in line and second in line, line


@then(parsers.parse('the build row "{build}" shows a PIPELINE value that ends with "{suffix}"'))
def pipeline_shortened(world: World, build: str, suffix: str) -> None:
    assert world.app is not None
    columns = [str(c.label.plain) for c in world.app.table.columns.values()]
    value = _build_row(world, build)[columns.index("PIPELINE")]
    assert value.endswith(suffix), value


@then(parsers.parse('the build row "{build}" shows "{text}" in the rendered line'))
def rendered_line_shows(world: World, build: str, text: str) -> None:
    assert world.app is not None
    table = world.app.table
    sha = world.fake.short_sha(build)
    lines = [table.render_line(y).text for y in range(1, table.row_count + 1)]
    line = next(line for line in lines if sha in line)
    assert text in line, line
