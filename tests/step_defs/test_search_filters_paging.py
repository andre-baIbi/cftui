from __future__ import annotations

import time

from pytest_bdd import given, parsers, scenarios, then, when

from cftui.api.models import Pipeline
from cftui.fuzzy import fuzzy_filter
from cftui.store.pager import BuildPager
from tests.conftest import World
from tests.fakes import BASE_TIME, oid

scenarios("search_filters_paging.feature")


@given(parsers.parse('{count:d} pipelines are cached including "{first}" and "{second}"'))
def many_pipelines(world: World, count: int, first: str, second: str) -> None:
    names = [f"team-{i:03d}/svc-{i:03d}" for i in range(count - 2)] + [second, first]
    world.vars["pipelines"] = [
        Pipeline(id=oid(n), name=n, project=n.split("/")[0], project_id="") for n in names
    ]


@when(parsers.parse('I fuzzy search for "{query}"'))
def fuzzy_search(world: World, query: str) -> None:
    started = time.perf_counter()
    world.result = fuzzy_filter(query, world.vars["pipelines"], lambda p: p.name)
    world.vars["elapsed_ms"] = (time.perf_counter() - started) * 1000


@then(parsers.parse('"{name}" is the first result'))
def first_result(world: World, name: str) -> None:
    assert world.result[0].name == name


@then(parsers.parse("the search took less than {ms:d} ms"))
def search_time(world: World, ms: int) -> None:
    assert world.vars["elapsed_ms"] < ms, world.vars["elapsed_ms"]


@given("the request count is noted")
def note_count(world: World) -> None:
    world.vars["request_baseline"] = len(world.fake.requests)
    world.vars["audit_baseline"] = len(world.audit.sent())


@when(parsers.parse('I press "/" and type "{text}"'))
def slash_type(world: World, text: str) -> None:
    world.press("slash", *list(text), "enter")


@then(parsers.parse('the table shows only "{name}"'))
def table_only(world: World, name: str) -> None:
    rows = world.table_rows()
    assert [r[0] for r in rows] == [name]


@when(parsers.parse('I open the pipeline "{name}"'))
def open_pipeline(world: World, name: str) -> None:
    rows = [r[0] for r in world.table_rows()]
    index = rows.index(name)
    world.press(*(["down"] * index), "enter")
    assert world.app is not None and world.app.scope.view == "builds"


@then(parsers.parse('the last request to "{path}" has "{pair}"'))
def last_request_has(world: World, path: str, pair: str) -> None:
    key, value = pair.split("=")
    assert world.fake.sent(path)[-1].url.params.get(key) == value


@then(parsers.parse('the last request to "/api/workflow" uses the ID of "{name}"'))
def uses_id(world: World, name: str) -> None:
    expected = next(
        p["metadata"]["id"] for p in world.fake.pipelines if p["metadata"]["name"] == name
    )
    assert world.fake.sent("/api/workflow")[-1].url.params.get("pipeline") == expected


@then(parsers.parse('the table shows only builds of "{name}" with status "{status}"'))
def only_builds_of(world: World, name: str, status: str) -> None:
    rows = world.table_rows()
    assert rows
    assert all(r[0] == status and r[1] == name for r in rows), rows


@when("the pipelines are loaded")
def pipelines_loaded(world: World) -> None:
    world.run(world.service.load_pipelines())


@then(parsers.parse('"{name}" resolves to exactly one pipeline ID'))
def resolves(world: World, name: str) -> None:
    ids = world.service.resolve_pipeline_ids(name)
    assert len(ids) == 1
    assert ids == [
        next(p["metadata"]["id"] for p in world.fake.pipelines if p["metadata"]["name"] == name)
    ]


# -- paging -------------------------------------------------------------------
@given(parsers.parse("the API holds {count:d} builds sorted by creation time descending"))
def many_builds(world: World, count: int) -> None:
    world.fake.add_pipeline("api/deploy")
    for i in range(count):
        world.fake.add_build(f"old{i}", "api/deploy", minutes_ago=10 + i)
    world.vars["original"] = {b["id"] for b in world.fake.builds}


@given(parsers.parse("the page size is {size:d}"))
def page_size(world: World, size: int) -> None:
    async def fetch(page: int, limit: int):  # type: ignore[no-untyped-def]
        return await world.client.list_builds(page=page, limit=limit)

    world.vars["pager"] = BuildPager(fetch, page_size=size)


@when("I load page 1")
def load_page_1(world: World) -> None:
    world.run(world.vars["pager"].reload())


@when("a new build is created on the server")
def new_build(world: World) -> None:
    world.fake.add_build("fresh", "api/deploy", minutes_ago=0)
    assert world.fake.builds[0]["created"] == BASE_TIME.isoformat()


@when("I load the remaining pages")
def load_rest(world: World) -> None:
    pager: BuildPager = world.vars["pager"]
    for _ in range(20):
        if pager.exhausted:
            break
        world.run(pager.load_more())


@then("the combined list has no duplicate build IDs")
def no_dupes(world: World) -> None:
    ids = [b.id for b in world.vars["pager"].items]
    assert len(ids) == len(set(ids))


@then(parsers.parse("every one of the {count:d} original builds is present"))
def all_present(world: World, count: int) -> None:
    ids = {b.id for b in world.vars["pager"].items}
    assert len(world.vars["original"]) == count
    assert world.vars["original"] <= ids


@then("the pager reports the end of the list")
def end_of_list(world: World) -> None:
    assert world.vars["pager"].exhausted


@then(parsers.parse('exactly {count:d} requests were sent to "{path}"'))
def requests_sent(world: World, count: int, path: str) -> None:
    assert len(world.fake.sent(path)) == count
