from __future__ import annotations

import json
import time

from pytest_bdd import given, parsers, scenarios, then, when

from cftui.logs.assemble import BANNER_PREFIX
from cftui.logs.sanitize import plain, sanitize_line
from tests.conftest import World
from tests.fakes import oid

scenarios("logs.feature")

STEP_LINES = {
    "main_clone": ["Cloning into 'repo'...", "\x1b[32mcloned\x1b[0m"],
    "build": ["docker build .", "ERROR: layer failed, retrying", "built image"],
    "test": ["pytest -q", "ERROR in test_a", "ERROR in test_b", "2 failed"],
}


def _steps(names: list[str]) -> list[tuple[str, str, list[str]]]:
    return [(n, "success", STEP_LINES.get(n, [f"{n} line"])) for n in names]


@given(parsers.parse('build "{name}" of "{pipeline}" finished with steps {names}'))
def finished_with_steps(world: World, name: str, pipeline: str, names: str) -> None:
    steps = [n.strip().strip('"') for n in names.split(",")]
    world.vars["steps"] = steps
    world.vars["build"] = name
    world.fake.add_build(name, pipeline, "success", steps=_steps(steps))


@given(parsers.parse('build "{name}" of "{pipeline}" finished with no log lines'))
def finished_no_lines(world: World, name: str, pipeline: str) -> None:
    world.fake.add_build(name, pipeline, "success", steps=[("build", "success", [])])
    world.fake.set_log(name, [])


@given("the log JSON lists the steps out of order")
def out_of_order(world: World) -> None:
    world.fake.set_log(world.vars["build"], _steps(world.vars["steps"]), order=[2, 0, 1])


def _log_lines(world: World) -> list[str]:
    assert world.app is not None
    assert world.app.scope.view == "logs", world.app.scope.view
    return world.app.log_view.lines


@then(parsers.parse("I see one log view with step banners {names} in that order"))
def banners_in_order(world: World, names: str) -> None:
    expected = [n.strip().strip('"') for n in names.replace(" in that order", "").split(",")]
    banners = [line for line in _log_lines(world) if line.startswith(BANNER_PREFIX)]
    found = [b[len(BANNER_PREFIX) :].split(" [")[0] for b in banners]
    assert found == expected


@then("every log line of every step is present exactly once")
def lines_once(world: World) -> None:
    lines = _log_lines(world)
    for step in world.vars["steps"]:
        for line in STEP_LINES[step]:
            assert lines.count(line) == 1, line


@when(parsers.parse('I open the step "{name}"'))
def open_step(world: World, name: str) -> None:
    rows = [r[0] for r in world.table_rows()]
    world.press(*(["down"] * rows.index(name)), "enter")


@then(parsers.parse('the log view shows only the lines of step "{name}"'))
def only_step(world: World, name: str) -> None:
    assert _log_lines(world) == STEP_LINES[name]


@when(parsers.parse('I search the log for "{needle}"'))
def search_log(world: World, needle: str) -> None:
    world.press("slash", *list(needle), "enter")
    world.settle()


@then(parsers.parse('the current match is the {ordinal} "{needle}" line'))
def current_match(world: World, ordinal: str, needle: str) -> None:
    lines = _log_lines(world)
    hits = [i for i, line in enumerate(lines) if needle in plain(line)]
    index = {"first": 0, "second": 1, "third": 2}[ordinal]
    assert world.app is not None
    assert world.app.log_view.current_match == hits[index]


@then(parsers.parse('the log view shows "{text}"'))
@then(parsers.parse('the log view says "{text}"'))
def log_says(world: World, text: str) -> None:
    assert any(text in line for line in _log_lines(world)), _log_lines(world)


@then(parsers.parse('the steps view lists "{first}" and "{second}"'))
def steps_listed(world: World, first: str, second: str) -> None:
    assert world.app is not None and world.app.scope.view == "steps"
    assert [r[0] for r in world.table_rows()] == [first, second]


@when(parsers.parse('the build "{name}" finishes and its log is published'))
def build_finishes(world: World, name: str) -> None:
    world.fake.finish(name)
    world.fake.set_log(name, _steps(["main_clone", "build"]))


@then(parsers.parse('the log view shows the step banner "{name}"'))
def banner_shown(world: World, name: str) -> None:
    assert any(line.startswith(f"{BANNER_PREFIX}{name} ") for line in _log_lines(world))


@then("no request to a Firebase or websocket endpoint is recorded")
def no_live_transport(world: World) -> None:
    for request in world.fake.requests:
        text = str(request.url).lower()
        assert "firebase" not in text and "/ws" not in text and request.url.scheme == "https"


# -- LOG-008 -----------------------------------------------------------------
RED, RESET = "\x1b[31m", "\x1b[0m"
OSC52 = "\x1b]52;c;ZXZpbA==\x07"
CURSOR = "\x1b[2J\x1b[H"


@given("a log line with a red color, an OSC 52 clipboard write, a cursor move and a bell")
def dangerous_line(world: World) -> None:
    world.vars["line"] = f"{RED}fail{RESET}{OSC52} step{CURSOR} done\x07"


@when("the line is sanitized")
def sanitize(world: World) -> None:
    world.result = sanitize_line(world.vars["line"])


@then("the red color sequence is kept")
def red_kept(world: World) -> None:
    assert RED in world.result and RESET in world.result


@then("the OSC 52, cursor-move and bell sequences are removed")
def removed(world: World) -> None:
    assert "\x1b]" not in world.result
    assert "\x1b[2J" not in world.result and "\x1b[H" not in world.result
    assert "\x07" not in world.result


@then("the visible text is unchanged")
def visible(world: World) -> None:
    assert plain(world.result) == "fail step done"


# -- LOG-005 (perf) ----------------------------------------------------------
@given(parsers.parse('build "{name}" of "{pipeline}" finished with a 100 MB log across 5 steps'))
def big_log(world: World, name: str, pipeline: str) -> None:
    world.fake.add_build(name, pipeline, "success", steps=[("s0", "success", ["x"])])
    line = "2026-12-02T10:00:00Z " + "x" * 90
    per_step = 100 * 1024 * 1024 // 5 // (len(line) + 1)
    steps = []
    for s in range(5):
        logs = [line] * per_step
        logs[per_step // 2] = "ERROR something broke"
        steps.append(
            {
                "name": f"step{s}",
                "status": "success",
                "logs": ["\n".join(logs)],
                "creationTimeStamp": f"2026-12-02T10:0{s}:00Z",
            }
        )
    progress_id = oid(f"pr{name}")
    world.fake.logs[f"/logs/{progress_id}.json"] = json.dumps({"steps": steps}).encode()
    world.vars["build"] = name


@when("I open the full log and measure")
def open_and_measure(world: World) -> None:
    started = time.perf_counter()
    world.press("l")
    world.vars["open_s"] = time.perf_counter() - started
    assert len(_log_lines(world)) > 900_000
    started = time.perf_counter()
    world.press("G")
    world.vars["end_s"] = time.perf_counter() - started
    started = time.perf_counter()
    world.press("slash", *list("ERROR"), "enter")
    world.settle()
    world.vars["search_s"] = time.perf_counter() - started


@then(parsers.parse("the first screen of log lines is visible within {seconds:d} seconds"))
def first_screen(world: World, seconds: int) -> None:
    assert world.vars["open_s"] < seconds, world.vars["open_s"]


@then(parsers.parse("jumping to the end responds within {seconds:d} second"))
def end_fast(world: World, seconds: int) -> None:
    assert world.vars["end_s"] < seconds, world.vars["end_s"]


@then(parsers.parse('searching for "ERROR" reports the match count within {seconds:d} seconds'))
def search_fast(world: World, seconds: int) -> None:
    assert world.app is not None
    assert world.app.flash_text == "/ERROR: 5 matches"
    assert world.vars["search_s"] < seconds, world.vars["search_s"]
