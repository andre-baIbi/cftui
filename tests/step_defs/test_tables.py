from __future__ import annotations

from pytest_bdd import given, parsers, scenarios, then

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
