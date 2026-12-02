from __future__ import annotations

from pytest_bdd import given, parsers, scenarios, then, when

from tests.conftest import World

scenarios("build_counts.feature")


def _pipeline_id(world: World, name: str) -> str:
    return next(p["metadata"]["id"] for p in world.fake.pipelines if p["metadata"]["name"] == name)


def _count_requests(world: World, name: str) -> list[object]:
    pid = _pipeline_id(world, name)
    return [
        r
        for r in world.fake.sent("/api/workflow")
        if r.url.params.get("pipeline") == pid and r.url.params.get("limit") == "1"
    ]


@given(parsers.parse('pipeline "{name}" has {count:d} builds'))
def pipeline_with_builds(world: World, name: str, count: int) -> None:
    world.fake.add_pipeline(name)
    for i in range(count):
        world.fake.add_build(f"{name}-{i}", name, minutes_ago=10 + i)


@given("the count requests are held")
def hold_counts(world: World) -> None:
    world.fake.hold("/api/workflow")


@when("the count requests are released")
def release_counts(world: World) -> None:
    world.fake.release("/api/workflow")
    world.settle()


@given(parsers.parse('the count response for "{name}" has no total'))
def no_total(world: World, name: str) -> None:
    world.fake.no_total.add(_pipeline_id(world, name))


@given(parsers.parse('the count request for "{name}" fails {times:d} times with status {status:d}'))
def count_fails(world: World, name: str, times: int, status: int) -> None:
    world.fake.fail(f"/api/workflow#pipeline={_pipeline_id(world, name)}", *([status] * times))


@then(parsers.parse('a count request with "limit=1" was sent for "{name}"'))
def count_sent(world: World, name: str) -> None:
    assert len(_count_requests(world, name)) == 1


@then(parsers.parse('no count request was sent for "{name}"'))
def count_not_sent(world: World, name: str) -> None:
    assert _count_requests(world, name) == []


@given(parsers.parse('the count requests for "{name}" are noted'))
def note_counts(world: World, name: str) -> None:
    world.vars["count_baseline"] = len(_count_requests(world, name))


@then(parsers.parse('{count:d} new count requests were sent for "{name}"'))
@then(parsers.parse('{count:d} new count request was sent for "{name}"'))
def new_counts(world: World, count: int, name: str) -> None:
    assert len(_count_requests(world, name)) - world.vars["count_baseline"] == count
