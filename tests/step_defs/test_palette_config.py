from __future__ import annotations

import re
from dataclasses import fields
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when
from rich.color import Color
from textual.strip import Strip

from cftui.palette import DEFAULT_PALETTE, load_palette
from tests.conftest import World

scenarios("palette_config.feature")

REPO = Path(__file__).resolve().parents[2]


def _write(world: World, text: str) -> Path:
    path = world.tmp_path / "config.toml"
    path.write_text(text.replace("\\n", "\n") + "\n")
    world.vars["config"] = path
    return path


@given("the config file contains")
def config_contains(world: World, docstring: str) -> None:
    _write(world, docstring)


@given("there is no config file")
def no_config(world: World) -> None:
    world.vars["config"] = world.tmp_path / "missing.toml"


@given(parsers.parse('the config file is "{relative}"'))
def config_is(world: World, relative: str) -> None:
    world.vars["config"] = REPO / relative


@given("CFTUI_CONFIG points to a file that contains")
def env_config(world: World, docstring: str, monkeypatch: pytest.MonkeyPatch) -> None:
    path = _write(world, docstring)
    monkeypatch.setenv("CFTUI_CONFIG", str(path))


@when("the palette is loaded")
def load(world: World) -> None:
    world.vars["palette"], world.vars["warnings"] = load_palette(world.vars["config"])


@when("the palette is loaded from the default location")
def load_default(world: World) -> None:
    world.vars["palette"], world.vars["warnings"] = load_palette()


def _apply(world: World) -> None:
    palette, warnings = load_palette(world.vars["config"])
    world.palette = palette
    world.startup_warnings = warnings


@given("the application is running with the config file")
def running_with_config(world: World) -> None:
    _apply(world)
    world.start_app()


@then(parsers.parse('the palette value "{role}" is "{value}"'))
def palette_value(world: World, role: str, value: str) -> None:
    assert getattr(world.vars["palette"], role) == value


@then("every other palette value equals the Codefresh default")
def others_default(world: World) -> None:
    palette = world.vars["palette"]
    changed = [
        f.name
        for f in fields(palette)
        if getattr(palette, f.name) != getattr(DEFAULT_PALETTE, f.name)
    ]
    assert changed == ["cursor"], changed


@then("every palette value equals the Codefresh default")
def all_default(world: World) -> None:
    assert world.vars["palette"] == DEFAULT_PALETTE


@then("there are no palette warnings")
def no_warnings(world: World) -> None:
    assert world.vars["warnings"] == []


@then(parsers.parse('the palette warnings include "{text}"'))
def warnings_include(world: World, text: str) -> None:
    assert any(text in w for w in world.vars["warnings"]), world.vars["warnings"]


# -- rendered colors -------------------------------------------------------------
def _hex(color: Color | None) -> str:
    assert color is not None
    t = color.get_truecolor()
    return f"#{t.red:02X}{t.green:02X}{t.blue:02X}"


def _line(world: World, y: int) -> Strip:
    assert world.app is not None
    return world.app.table.render_line(y)


def _first(strip: Strip):  # type: ignore[no-untyped-def]
    return next(s.style for s in strip if s.text.strip() and s.style is not None)


@given(parsers.parse('{count:d} pipelines exist in project "{project}"'))
def pipelines_exist(world: World, count: int, project: str) -> None:
    _apply(world)  # the config of the scenario is read before the app starts
    for i in range(count):
        world.fake.add_pipeline(f"{project}/pipeline-{i}")


@when("I move the cursor away from rows 2 and 3")
def cursor_away(world: World) -> None:
    assert world.app is not None
    world.app.table.move_cursor(row=5, animate=False)
    world.settle()


ELEMENTS = {
    "background of row 2": lambda w: _hex(_first(_line(w, 2)).bgcolor),
    "background of row 3": lambda w: _hex(_first(_line(w, 3)).bgcolor),
    "table header background": lambda w: _hex(_first(_line(w, 0)).bgcolor),
    "cursor row background": lambda w: _hex(_first(_line(w, w.app.table.cursor_row + 1)).bgcolor),
    "text of row 2": lambda w: _hex(_first(_line(w, 2)).color),
}


@then(
    parsers.re(
        r"the (?P<element>"
        + "|".join(map(re.escape, ELEMENTS))
        + r') is drawn in "(?P<expected>[^"]+)"'
    )
)
def element_drawn(world: World, element: str, expected: str) -> None:
    assert ELEMENTS[element](world) == expected


@then(parsers.parse('the status "{status}" in the table is drawn in "{expected}"'))
def status_in_table(world: World, status: str, expected: str) -> None:
    assert world.app is not None
    table = world.app.table
    rows = [_line(world, y) for y in range(1, table.row_count + 1)]
    target = next(i for i, strip in enumerate(rows) if status in strip.text)
    other = next(i for i in range(table.row_count) if i != target)
    table.move_cursor(row=other, animate=False)  # the cursor row has its own colors
    world.settle()
    for segment in _line(world, target + 1):
        if segment.text.strip() == status and segment.style is not None:
            assert _hex(segment.style.color) == expected
            return
    raise AssertionError(f"status {status} not drawn")


@given(parsers.parse('pipeline "{name}" has a "{status}" build "{build}"'))
def status_build(world: World, name: str, status: str, build: str) -> None:
    if world.palette is None and "config" in world.vars:
        _apply(world)
    if not any(p["metadata"]["name"] == name for p in world.fake.pipelines):
        world.fake.add_pipeline(name)
    world.fake.add_build(build, name, status)


@then(parsers.parse('the active theme is "{name}"'))
def theme_active(world: World, name: str) -> None:
    assert world.app is not None and world.app.theme == name
