from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from tests.conftest import World
from tests.fakes import KEY, oid

pytestmark = pytest.mark.skipif(
    shutil.which("jq") is None or shutil.which("bash") is None, reason="needs bash and jq"
)

scenarios("probe_write.feature")

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "tools" / "probe-write.sh"
STUB = REPO / "tests" / "stub_curl.py"


def _state(world: World) -> dict[str, Any]:
    return dict(json.loads((world.tmp_path / "stub" / "state.json").read_text()))


def _calls(world: World) -> list[dict[str, Any]]:
    path = world.tmp_path / "stub" / "calls.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines()]


@given(parsers.parse('the sandbox project "{project}" has the pipelines'))
def sandbox(world: World, project: str, datatable: list[list[str]]) -> None:
    stub = world.tmp_path / "stub"
    stub.mkdir()
    project_id = oid(project)
    state: dict[str, Any] = {
        "projects": {project: {"id": project_id, "projectName": project}},
        "pipelines": {},
        "secrets": {},
        "mode": "keep",
    }
    for name, text in datatable[1:]:
        variables = []
        for pair in [p.strip() for p in text.split(",") if p.strip()]:
            key, _, value = pair.partition("=")
            if value == "*":
                state["secrets"][f"{name}:{key}"] = f"real-{key}"
                variables.append({"key": key, "value": "*****", "encrypted": True})
            else:
                variables.append({"key": key, "value": value})
        state["pipelines"][name] = {
            "metadata": {"id": oid(name), "name": name, "projectId": project_id, "revision": 1},
            "spec": {"variables": variables},
        }
    (stub / "state.json").write_text(json.dumps(state))


def _set_mode(world: World, mode: str) -> None:
    state = _state(world)
    state["mode"] = mode
    (world.tmp_path / "stub" / "state.json").write_text(json.dumps(state))


@given("Codefresh keeps resent masked values")
def keeps(world: World) -> None:
    _set_mode(world, "keep")


@given("Codefresh saves resent masked values as they are")
def loses(world: World) -> None:
    _set_mode(world, "lose")


def _run(world: World, args: list[str], answer: str) -> None:
    bin_dir = world.tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    curl = bin_dir / "curl"
    curl.write_text(f'#!/bin/sh\nexec {sys.executable} {STUB} "$@"\n')
    curl.chmod(0o755)
    token = world.tmp_path / "token"
    token.write_text(KEY + "\n")
    token.chmod(0o600)
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "STUB_DIR": str(world.tmp_path / "stub"),
        "CFTUI_TOKEN_FILE": str(token),
    }
    work = world.tmp_path / "work"
    work.mkdir(exist_ok=True)
    result = subprocess.run(  # noqa: S603
        [shutil.which("bash") or "bash", str(SCRIPT), *args],
        input=answer + "\n",
        capture_output=True,
        text=True,
        env=env,
        cwd=work,
        timeout=60,
        check=False,
    )
    world.vars["probe"] = result


@when(parsers.parse('I run the write probe and type "{answer}"'))
def run_probe(world: World, answer: str) -> None:
    _run(world, [], answer)


@when(parsers.re(r'I run the write probe with "(?P<args>[^"]+)"$'))
def run_probe_only_args(world: World, args: str) -> None:
    _run(world, args.split(), "")


@when(parsers.parse('I run the write probe with "{args}" and type "{answer}"'))
def run_probe_args(world: World, args: str, answer: str) -> None:
    _run(world, args.split(), answer)


def _output(world: World) -> str:
    result = world.vars["probe"]
    return str(result.stdout + result.stderr)


@then(parsers.parse('the probe output contains "{text}"'))
def output_contains(world: World, text: str) -> None:
    assert text in _output(world), _output(world)


@then(parsers.parse('the probe output does not contain "{text}"'))
def output_not(world: World, text: str) -> None:
    assert text not in _output(world)


@then(parsers.parse("the probe exits with code {code:d}"))
def exit_code(world: World, code: int) -> None:
    assert world.vars["probe"].returncode == code


@then(parsers.parse('every write went to "{name}"'))
def writes_to(world: World, name: str) -> None:
    from urllib.parse import quote

    writes = [c for c in _calls(world) if c["method"] != "GET"]
    assert writes
    assert all(c["url"].endswith("/pipelines/" + quote(name, safe="")) for c in writes)


@then(parsers.parse('the pipeline "{name}" has the variables "{text}" again'))
def restored(world: World, name: str, text: str) -> None:
    variables = _state(world)["pipelines"][name]["spec"]["variables"]
    assert ", ".join(f"{v['key']}={v['value']}" for v in variables) == text


@then("no request was made by the probe")
def no_request(world: World) -> None:
    assert _calls(world) == []


@then("the probe made no write")
def no_write(world: World) -> None:
    assert [c for c in _calls(world) if c["method"] != "GET"] == []


@then(parsers.parse('no curl command line contains "{text}"'))
def argv_clean(world: World, text: str) -> None:
    calls = _calls(world)
    assert calls
    assert all(text not in " ".join(c["argv"]) for c in calls)


@then("every curl command line reads the header from a file")
def header_file(world: World) -> None:
    for call in _calls(world):
        argv = call["argv"]
        headers = [argv[i + 1] for i, a in enumerate(argv[:-1]) if a == "-H"]
        assert any(h.startswith("@") for h in headers), argv


@given(parsers.parse('the pipeline "{name}" still has the probe variable'))
def leftover(world: World, name: str) -> None:
    state = _state(world)
    state["pipelines"][name]["spec"]["variables"].append(
        {"key": "CFTUI_PROBE_SECRET", "value": "*****", "encrypted": True}
    )
    (world.tmp_path / "stub" / "state.json").write_text(json.dumps(state))


@given(parsers.parse('Codefresh refuses every write with "{message}"'))
def refuses(world: World, message: str) -> None:
    state = _state(world)
    state["refuse_writes"] = message
    (world.tmp_path / "stub" / "state.json").write_text(json.dumps(state))
