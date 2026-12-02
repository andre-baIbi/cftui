from __future__ import annotations

import httpx
from pytest_bdd import given, parsers, scenarios, then, when

from cftui.api.errors import ApiError
from tests.conftest import World

scenarios("freshness_errors.feature")


@given(parsers.parse('the clock is "{stamp}"'))
@when(parsers.parse('the clock is "{stamp}"'))
def clock_is(world: World, stamp: str) -> None:
    world.clock.set(stamp)
    if world.app is not None:
        world.app.update_chrome()


@given("the builds view refreshed successfully")
@when("the builds view refreshes successfully")
def builds_refresh(world: World) -> None:
    world.command("builds")
    world.vars["rows"] = world.table_rows()
    assert world.vars["rows"]


@when(parsers.parse("the next builds refresh fails with status {status:d} after retries"))
def builds_refresh_fails(world: World, status: int) -> None:
    world.fake.fail("/api/workflow", status, status, status)
    world.press("r")


@then(parsers.parse('the builds view title shows "{text}"'))
def title_shows(world: World, text: str) -> None:
    assert text in world.widget_text("#title"), world.widget_text("#title")


@then(parsers.parse('the header shows "{text}"'))
def header_shows(world: World, text: str) -> None:
    assert text in world.widget_text("#header"), world.widget_text("#header")


@then(parsers.parse('the builds view still shows the data from "{stamp}"'))
def still_old_data(world: World, stamp: str) -> None:
    assert world.table_rows() == world.vars["rows"]
    assert f"updated {stamp}" in world.widget_text("#title")


# -- client error handling ----------------------------------------------------
@given(parsers.parse('"GET {path}" returns {status:d}'))
def returns_status(world: World, path: str, status: int) -> None:
    world.fake.fail(path, status)


@given(parsers.parse('"GET {path}" returns {status:d} twice and then 200'))
def returns_twice(world: World, path: str, status: int) -> None:
    world.fake.fail(path, status, status)


@given(
    parsers.parse('"GET {path}" returns {status:d} with "Retry-After: {seconds:d}" and then 200')
)
def returns_retry_after(world: World, path: str, status: int, seconds: int) -> None:
    world.fake.fail(path, status)
    world.fake.headers[f"{path}:{status}"] = {"Retry-After": str(seconds)}


@given(parsers.parse('"GET {path}" returns {status:d} 3 times'))
def returns_three(world: World, path: str, status: int) -> None:
    world.fake.fail(path, status, status, status)


@given(parsers.parse('"GET {path}" times out 3 times'))
def times_out(world: World, path: str) -> None:
    world.fake.fail(path, httpx.ReadTimeout, httpx.ReadTimeout, httpx.ReadTimeout)


@when("the client asks who I am")
def ask_whoami(world: World) -> None:
    world.attempt(world.client.whoami())


@when("the client lists pipelines")
def list_pipelines(world: World) -> None:
    world.attempt(world.client.list_pipelines())


@when("the client lists builds")
def list_builds(world: World) -> None:
    world.attempt(world.client.list_builds())


@then(parsers.parse('the error message is "{message}"'))
def error_message(world: World, message: str) -> None:
    assert isinstance(world.error, ApiError), world.error
    assert world.error.message == message


@then(parsers.parse('the error message starts with "{prefix}"'))
def error_prefix(world: World, prefix: str) -> None:
    assert isinstance(world.error, ApiError), world.error
    assert world.error.message.startswith(prefix), world.error.message


@then(parsers.parse('exactly {count:d} request was sent to "{path}"'))
@then(parsers.parse('exactly {count:d} requests were sent to "{path}"'))
def requests_sent(world: World, count: int, path: str) -> None:
    assert len(world.fake.sent(path)) == count


@then("the builds are returned")
def builds_returned(world: World) -> None:
    assert world.error is None, world.error
    assert len(world.result) == 1


@then("the waits between attempts increase")
def waits_increase(world: World) -> None:
    assert len(world.sleeps) == 2
    assert world.sleeps[0] < world.sleeps[1]


@then("the throttle indicator was on while waiting and is off after success")
def throttle_indicator(world: World) -> None:
    assert world.throttle_events[:2] == [True, True]
    assert world.throttle_events[-1] is False


@then(parsers.parse("the client waited {seconds:d} seconds before retrying"))
def waited(world: World, seconds: int) -> None:
    assert world.error is None
    assert world.sleeps == [float(seconds)]
