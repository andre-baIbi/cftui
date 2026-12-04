from pytest_bdd import given, parsers, scenarios, then, when

from tests.conftest import World, _open_project_vars, _select_row

scenarios("variables_sort.feature")


@given(parsers.parse('pipeline "{name}" has {count:d} variables'))
def _n_vars(world: World, name: str, count: int) -> None:
    world.fake.set_pipeline_variables(name, ", ".join(f"V{i}={i}" for i in range(count)))


@when(parsers.parse('I open the variables of project "{name}"'))
def _open_project(world: World, name: str) -> None:
    _open_project_vars(world, name)


@given(parsers.parse('I selected the row "{row}"'))
def _selected(world: World, row: str) -> None:
    _select_row(world, row)


@when(parsers.parse('I press "{key}" {times:d} times'))
def _press_times(world: World, key: str, times: int) -> None:
    for _ in range(times):
        world.press(key)


@then(parsers.parse('the keys are "{keys}" in this order'))
def _keys_in_order(world: World, keys: str) -> None:
    shown = [row[0] for row in world.table_rows()]
    assert shown == [k.strip() for k in keys.split(",")], shown


@then(parsers.parse('the cursor is on the row "{row}"'))
def _cursor_on(world: World, row: str) -> None:
    assert world.app is not None
    rows = [r[0] for r in world.table_rows()]
    assert rows[world.app.table.cursor_row] == row, (rows, world.app.table.cursor_row)
