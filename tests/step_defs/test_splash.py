from pytest_bdd import given, parsers, scenarios, then, when
from rich.style import Style
from textual.widgets import Input

from cftui.palette import load_palette
from cftui.startup import load_startup
from cftui.views.splash import Splash, full_logo, word
from tests.conftest import World
from tests.step_defs.test_palette_config import _write

scenarios("splash.feature")


def _splash(world: World) -> Splash:
    assert world.app is not None
    return world.app.screen.query_one(Splash)


@given("the splash screen is on")
def _splash_on(world: World) -> None:
    world.splash = True


@given(parsers.parse("the terminal is {width:d} x {height:d}"))
def _terminal(world: World, width: int, height: int) -> None:
    world.size = (width, height)


@given(parsers.parse('project "{name}" exists'))
def _project(world: World, name: str) -> None:
    world.fake.project(name)


@when(parsers.parse("{seconds:f} seconds of real time pass"))
def _real_time(world: World, seconds: float) -> None:
    assert world.pilot is not None
    world.run(world.pilot.pause(seconds))
    world.settle()


@when("I click the splash screen")
def _click(world: World) -> None:
    assert world.pilot is not None
    world.run(world.pilot.click(Splash))
    world.settle()


@then(parsers.re(r"the splash screen is (?P<state>shown|hidden)"))
def _splash_state(world: World, state: str) -> None:
    assert world.app is not None
    assert world.app.splash_shown is (state == "shown")


@then("the screen shows the full logo")
def _full(world: World) -> None:
    assert _splash(world).art == full_logo()


@then(parsers.re(r"the splash shows (?P<art>the full logo|the word|nothing)"))
def _art(world: World, art: str) -> None:
    assert world.app is not None
    if art == "nothing":
        assert not world.app.splash_shown
        return
    assert _splash(world).art == (full_logo() if art == "the full logo" else word())
    # Measured on the screen: every line of the art is drawn, none is cut.
    region = _splash(world).content_region
    assert len(_splash(world).art) <= region.height
    assert max(len(line) for line in _splash(world).art) <= region.width


@then("the command prompt is closed")
def _prompt_closed(world: World) -> None:
    assert world.app is not None
    prompt = world.app.query_one("#prompt", Input)
    assert not prompt.has_focus
    assert not prompt.has_class("-visible")
    assert prompt.value == ""


@then(parsers.parse('a request was sent to "{path}"'))
def _sent(world: World, path: str) -> None:
    assert any(r.url.path == path for r in world.fake.requests), [
        str(r.url) for r in world.fake.requests
    ]


@then(parsers.parse('the row "{name}" is in the table'))
def _row_in_table(world: World, name: str) -> None:
    assert name in [r[0] for r in world.table_rows()]


@then(parsers.parse('the logo is drawn in "{fg}" on "{bg}"'))
def _logo_colors(world: World, fg: str, bg: str) -> None:
    splash = _splash(world)
    seen: set[tuple[str, str]] = set()
    for y in range(splash.size.height):
        for segment in splash.render_line(y):
            style: Style | None = segment.style
            if "█" in segment.text and style is not None:
                assert style.color is not None and style.bgcolor is not None
                seen.add(
                    (
                        style.color.get_truecolor().hex.upper(),
                        style.bgcolor.get_truecolor().hex.upper(),
                    )
                )
    assert seen == {(fg, bg)}, seen


@given(parsers.parse('the config text is "{text}"'))
def _config_text(world: World, text: str) -> None:
    _write(world, text)


@when("the startup settings are loaded")
def _load(world: World) -> None:
    world.vars["startup"], world.vars["startup_warnings"] = load_startup(world.vars["config"])


@then(parsers.re(r"the splash setting is (?P<state>on|off)"))
def _setting(world: World, state: str) -> None:
    assert world.vars["startup"].splash is (state == "on")


@then(parsers.re(r'the startup warnings are "(?P<text>.*)"$'))
def _warnings(world: World, text: str) -> None:
    assert world.vars["startup_warnings"] == ([text] if text else [])


# The same steps as in test_palette_config.py: pytest-bdd steps are scoped to their module.
@given("the config file contains")
def _config_contains(world: World, docstring: str) -> None:
    _write(world, docstring)


@given("there is no config file")
def _no_config(world: World) -> None:
    world.vars["config"] = world.tmp_path / "missing.toml"


@when("the palette is loaded")
def _load_palette(world: World) -> None:
    world.vars["palette"], world.vars["warnings"] = load_palette(world.vars["config"])


@then("there are no palette warnings")
def _no_palette_warnings(world: World) -> None:
    assert world.vars["warnings"] == []
