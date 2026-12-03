"""Palette checks measured on rendered lines, using the WCAG 2 contrast ratio."""

from __future__ import annotations

from pytest_bdd import given, parsers, scenarios, then, when
from rich.color import Color
from rich.style import Style
from textual.strip import Strip

from cftui.palette import DEFAULT_PALETTE
from tests.conftest import World

scenarios("palette.feature")


def luminance(rgb: tuple[int, int, int]) -> float:
    def channel(c: int) -> float:
        v = c / 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _line(world: World, y: int) -> Strip:
    assert world.app is not None
    return world.app.table.render_line(y)


def _first_text_style(strip: Strip) -> Style:
    for segment in strip:
        if segment.text.strip() and segment.style is not None:
            return segment.style
    raise AssertionError("no text on the line")


def _rgb(color: Color | None) -> tuple[int, int, int]:
    assert color is not None
    t = color.get_truecolor()
    return (t.red, t.green, t.blue)


def _bg(world: World, row: int) -> tuple[int, int, int]:
    """Background of table row *row* (1-based; y=0 is the header)."""
    return _rgb(_first_text_style(_line(world, row)).bgcolor)


def _fg(world: World, row: int) -> tuple[int, int, int]:
    return _rgb(_first_text_style(_line(world, row)).color)


def _hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(*rgb)


@given(parsers.parse('{count:d} pipelines exist in project "{project}"'))
def pipelines_exist(world: World, count: int, project: str) -> None:
    for i in range(count):
        world.fake.add_pipeline(f"{project}/pipeline-{i}")


@then(parsers.parse('the active theme is "{name}"'))
def theme_active(world: World, name: str) -> None:
    assert world.app is not None and world.app.theme == name


@then("the theme colors are")
def theme_colors(world: World, datatable: list[list[str]]) -> None:
    assert world.app is not None
    theme = world.app.get_theme(world.app.theme)
    assert theme is not None
    for role, expected in datatable[1:]:
        assert str(getattr(theme, role)).upper() == expected, role


@when("I move the cursor away from rows 2 and 3")
def cursor_away(world: World) -> None:
    assert world.app is not None
    world.app.table.move_cursor(row=5, animate=False)
    world.settle()


@then(parsers.parse("rows {a:d} and {b:d} have different backgrounds"))
def different(world: World, a: int, b: int) -> None:
    assert _bg(world, a) != _bg(world, b)


@then(parsers.parse("rows {a:d} and {b:d} have the same background"))
def same(world: World, a: int, b: int) -> None:
    assert _bg(world, a) == _bg(world, b)


@then(
    parsers.parse(
        "the contrast ratio between the backgrounds of rows {a:d} and {b:d} "
        "is between {low:f} and {high:f}"
    )
)
def subtle(world: World, a: int, b: int, low: float, high: float) -> None:
    ratio = contrast(_bg(world, a), _bg(world, b))
    assert low <= ratio <= high, (ratio, _hex(_bg(world, a)), _hex(_bg(world, b)))


@then(parsers.parse("the text contrast on row {row:d} is at least {minimum:f}"))
def text_contrast(world: World, row: int, minimum: float) -> None:
    ratio = contrast(_fg(world, row), _bg(world, row))
    assert ratio >= minimum, ratio


@then(parsers.parse("the text contrast on the cursor row is at least {minimum:f}"))
def cursor_contrast(world: World, minimum: float) -> None:
    assert world.app is not None
    row = world.app.table.cursor_row + 1
    ratio = contrast(_fg(world, row), _bg(world, row))
    assert ratio >= minimum, (ratio, _hex(_fg(world, row)), _hex(_bg(world, row)))


@then("the cursor row background differs from both row colors")
def cursor_differs(world: World) -> None:
    assert world.app is not None
    cursor = world.app.table.cursor_row + 1
    assert _bg(world, cursor) not in (_bg(world, 2), _bg(world, 3))


@then(parsers.parse('the table header background is "{expected}"'))
def header_bg(world: World, expected: str) -> None:
    assert _hex(_rgb(_first_text_style(_line(world, 0)).bgcolor)) == expected


@then(parsers.parse('the status "{status}" is drawn in "{expected}"'))
def status_color(status: str, expected: str) -> None:
    style = Style.parse(DEFAULT_PALETTE.status_style(status))
    assert _hex(_rgb(style.color)) == expected


def _widget_line(world: World, selector: str, y: int = 0) -> Strip:
    from textual.geometry import Region

    assert world.app is not None
    widget = world.app.query_one(selector)
    return widget.render_lines(Region(0, y, widget.size.width, 1))[0]


def _colors(strip: Strip, *, text: bool = True) -> tuple[str, str | None]:
    style = (
        _first_text_style(strip) if text else next(s.style for s in strip if s.style is not None)
    )
    fg = _hex(_rgb(style.color)) if text and style.color is not None else None
    return _hex(_rgb(style.bgcolor)), fg


@then(parsers.parse('row {row:d} of the table is drawn on "{bg}" with text "{fg}"'))
def row_drawn(world: World, row: int, bg: str, fg: str) -> None:
    assert _colors(_line(world, row)) == (bg, fg)


@then(parsers.parse('the empty area below the table is drawn on "{bg}"'))
def below_table(world: World, bg: str) -> None:
    assert world.app is not None
    blank = _line(world, world.app.table.row_count + 3)
    assert _colors(blank, text=False)[0] == bg


@then(parsers.parse('the title line is drawn on "{bg}"'))
def title_line(world: World, bg: str) -> None:
    assert _colors(_widget_line(world, "#title"))[0] == bg


@then(parsers.parse('the breadcrumb bar keeps the Codefresh panel color "{bg}"'))
def crumbs_bar(world: World, bg: str) -> None:
    assert _colors(_widget_line(world, "#crumbs"))[0] == bg


@then(parsers.parse('the log view is drawn on "{bg}" with text "{fg}"'))
def log_drawn(world: World, bg: str, fg: str) -> None:
    assert world.app is not None and world.app.scope.view == "logs"
    lines = world.app.log_view.lines
    y = next(i for i, line in enumerate(lines) if line.strip() and not line.startswith("── "))
    assert _colors(_widget_line(world, "#log", y)) == (bg, fg)


@then(parsers.parse('the cursor row is drawn on "{bg}" with text "{fg}"'))
def cursor_drawn(world: World, bg: str, fg: str) -> None:
    assert world.app is not None
    assert _colors(_line(world, world.app.table.cursor_row + 1)) == (bg, fg)
