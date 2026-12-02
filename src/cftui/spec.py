"""Pure functions over pipeline and project objects (V2): variables, triggers, workflow.

Nothing here talks to the network. Every change returns a new object plus a summary
that the confirmation dialog shows. Encrypted values are never known: they stay "*****".
"""

from __future__ import annotations

import copy
import difflib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import yaml

MASK = "*****"
_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class SpecError(Exception):
    """A change that cannot be sent (shown to the user, nothing is sent)."""


# -- variables -------------------------------------------------------------------
@dataclass(frozen=True)
class Variable:
    key: str
    value: str
    encrypted: bool

    @property
    def shown(self) -> str:
        return MASK if self.encrypted else self.value


def _raw_variables(obj: Mapping[str, Any], kind: str) -> list[Any]:
    if kind == "pipeline":
        spec = obj.get("spec") or {}
        raw = spec.get("variables") if isinstance(spec, Mapping) else None
    else:
        raw = obj.get("variables")
    return list(raw) if isinstance(raw, list) else []


def variables(obj: Mapping[str, Any], kind: str) -> list[Variable]:
    out = []
    for item in _raw_variables(obj, kind):
        if isinstance(item, Mapping) and item.get("key"):
            encrypted = bool(item.get("encrypted"))
            value = MASK if encrypted else str(item.get("value", ""))
            out.append(Variable(str(item["key"]), value, encrypted))
    return out


def has_encrypted(obj: Mapping[str, Any], kind: str) -> bool:
    return any(v.encrypted for v in variables(obj, kind))


def validate_name(key: str, existing: list[Variable]) -> None:
    if not _NAME.match(key):
        raise SpecError(
            f"invalid name '{key}': use letters, digits and _, not starting with a digit"
        )
    if any(v.key == key for v in existing):
        raise SpecError(f"variable '{key}' already exists: use e to change it")


def _payload(vars_: list[Variable], new_secrets: dict[str, str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for v in vars_:
        item: dict[str, Any] = {"key": v.key, "value": new_secrets.get(v.key, v.value)}
        if v.encrypted:
            item["encrypted"] = True
        out.append(item)
    return out


@dataclass(frozen=True)
class Change:
    """What will be sent: the new object (or body) and the lines for the dialog."""

    body: Any
    summary: list[str]
    done: str  # flash message after success


def _with_variables(
    obj: Mapping[str, Any], kind: str, vars_: list[Variable], secrets: dict[str, str]
) -> Any:
    payload = _payload(vars_, secrets)
    if kind == "project":
        return payload
    new = copy.deepcopy(dict(obj))
    spec = dict(new.get("spec") or {})
    spec["variables"] = payload
    new["spec"] = spec
    return new


def add_variable(
    obj: Mapping[str, Any], kind: str, key: str, value: str, encrypted: bool
) -> Change:
    current = variables(obj, kind)
    validate_name(key, current)
    new_var = Variable(key, MASK if encrypted else value, encrypted)
    secrets = {key: value} if encrypted else {}
    line = f"+ {key} = {MASK} (encrypted)" if encrypted else f"+ {key} = {value}"
    return Change(
        _with_variables(obj, kind, [*current, new_var], secrets), [line], f"applied: + {key}"
    )


def change_variable(
    obj: Mapping[str, Any], kind: str, key: str, value: str, encrypted: bool
) -> Change:
    current = variables(obj, kind)
    old = next((v for v in current if v.key == key), None)
    if old is None:
        raise SpecError(f"variable '{key}' does not exist")
    updated = [
        Variable(key, MASK if encrypted else value, encrypted) if v.key == key else v
        for v in current
    ]
    secrets = {key: value} if encrypted else {}
    new_shown = f"{MASK} (encrypted)" if encrypted else value
    if not old.encrypted and not encrypted and old.value == value:
        raise SpecError("no changes")
    line = f"~ {key}: {old.shown} → {new_shown}"
    return Change(_with_variables(obj, kind, updated, secrets), [line], f"applied: ~ {key}")


def delete_variable(obj: Mapping[str, Any], kind: str, key: str) -> Change:
    current = variables(obj, kind)
    if not any(v.key == key for v in current):
        raise SpecError(f"variable '{key}' does not exist")
    remaining = [v for v in current if v.key != key]
    return Change(_with_variables(obj, kind, remaining, {}), [f"- {key}"], f"applied: - {key}")


# -- triggers --------------------------------------------------------------------
@dataclass(frozen=True)
class Trigger:
    name: str
    type: str
    source: str
    events: str
    branch: str
    enabled: bool
    event: str = ""  # event triggers: the hermes event URI

    @property
    def is_git(self) -> bool:
        return self.type == "git"


def git_triggers(pipeline: Mapping[str, Any]) -> list[Trigger]:
    spec = pipeline.get("spec") or {}
    raw = spec.get("triggers") if isinstance(spec, Mapping) else None
    out = []
    for t in raw if isinstance(raw, list) else []:
        if not isinstance(t, Mapping):
            continue
        events = t.get("events")
        out.append(
            Trigger(
                name=str(t.get("name") or t.get("id") or "?"),
                type=str(t.get("type") or "git"),
                source=str(t.get("repo") or "-"),
                events=", ".join(map(str, events)) if isinstance(events, list) else "-",
                branch=str(t.get("branchRegex") or "-"),
                enabled=not bool(t.get("disabled")),
            )
        )
    return out


def event_triggers(raw: list[Mapping[str, Any]]) -> list[Trigger]:
    out = []
    for t in raw:
        event = str(t.get("event") or "")
        parts = event.split(":")
        kind = parts[0] if parts and parts[0] else "event"
        # cron:codefresh:<expression>:<message>:<id>
        source = parts[2] if kind == "cron" and len(parts) > 2 else ":".join(parts[1:]) or "-"
        out.append(Trigger(kind, kind, source, "-", "-", True, event=event))
    return out


def _with_triggers(pipeline: Mapping[str, Any], triggers: list[Any]) -> Any:
    new = copy.deepcopy(dict(pipeline))
    spec = dict(new.get("spec") or {})
    spec["triggers"] = triggers
    new["spec"] = spec
    return new


def toggle_git_trigger(pipeline: Mapping[str, Any], name: str) -> Change:
    spec = pipeline.get("spec") or {}
    raw = [dict(t) for t in (spec.get("triggers") or []) if isinstance(t, Mapping)]
    for t in raw:
        if str(t.get("name")) == name:
            before = "disabled" if t.get("disabled") else "enabled"
            t["disabled"] = not t.get("disabled")
            after = "disabled" if t["disabled"] else "enabled"
            line = f"~ trigger {name}: {before} → {after}"
            return Change(_with_triggers(pipeline, raw), [line], f"applied: trigger {name} {after}")
    raise SpecError(f"trigger '{name}' does not exist")


def delete_git_trigger(pipeline: Mapping[str, Any], name: str) -> Change:
    spec = pipeline.get("spec") or {}
    raw = [dict(t) for t in (spec.get("triggers") or []) if isinstance(t, Mapping)]
    remaining = [t for t in raw if str(t.get("name")) != name]
    if len(remaining) == len(raw):
        raise SpecError(f"trigger '{name}' does not exist")
    return Change(
        _with_triggers(pipeline, remaining), [f"- trigger {name}"], f"applied: - trigger {name}"
    )


# -- workflow --------------------------------------------------------------------
@dataclass(frozen=True)
class WorkflowSource:
    inline: bool
    repo: str = ""
    path: str = ""
    revision: str = ""
    context: str = ""

    @property
    def header(self) -> list[str]:
        if self.inline:
            return ["# source: inline (steps are stored in Codefresh)"]
        ref = f"{self.repo} {self.path} @ {self.revision}"
        ctx = f" (context {self.context})" if self.context else ""
        return [f"# source: git {ref}{ctx}", "# the steps live in that file; edit them in git"]

    @property
    def summary(self) -> str:
        return "inline" if self.inline else f"git {self.repo} {self.path}"


def workflow_source(pipeline: Mapping[str, Any]) -> WorkflowSource:
    spec = pipeline.get("spec") or {}
    template = spec.get("specTemplate") if isinstance(spec, Mapping) else None
    if isinstance(template, Mapping) and template.get("location", "git") == "git":
        return WorkflowSource(
            inline=False,
            repo=str(template.get("repo", "?")),
            path=str(template.get("path", "codefresh.yml")),
            revision=str(template.get("revision", "?")),
            context=str(template.get("context", "")),
        )
    return WorkflowSource(inline=True)


def to_yaml(pipeline: Mapping[str, Any]) -> str:
    return yaml.safe_dump(dict(pipeline), sort_keys=False, allow_unicode=True, width=100)


def edit_workflow(pipeline: Mapping[str, Any], edited_text: str) -> Change:
    """Validate an edited YAML file and describe it as a change (a unified diff)."""
    before = to_yaml(pipeline)
    if edited_text.strip() == before.strip():
        raise SpecError("no changes")
    try:
        edited = yaml.safe_load(edited_text)
    except yaml.YAMLError as exc:
        raise SpecError("invalid YAML: the file was not sent") from exc
    if not isinstance(edited, Mapping):
        raise SpecError("invalid YAML: the file was not sent")
    old_meta = pipeline.get("metadata") or {}
    new_meta = edited.get("metadata") or {}
    for field in ("name", "id", "project"):
        if old_meta.get(field) != (new_meta.get(field) if isinstance(new_meta, Mapping) else None):
            raise SpecError("renaming a pipeline is not supported here")
    diff = [
        line.rstrip("\n")
        for line in difflib.unified_diff(
            before.splitlines(),
            to_yaml(edited).splitlines(),
            "current",
            "edited",
            n=1,
            lineterm="",
        )
    ]
    return Change(dict(edited), diff[2:], "applied: workflow updated")


# -- selector and settings -------------------------------------------------------
def section_summaries(
    pipeline: Mapping[str, Any], events: list[Trigger] | None, builds: int | None
) -> dict[str, str]:
    vars_ = variables(pipeline, "pipeline")
    encrypted = sum(v.encrypted for v in vars_)
    git = len(git_triggers(pipeline))
    kinds: dict[str, int] = {}
    for t in events or []:
        kinds[t.type] = kinds.get(t.type, 0) + 1
    trigger_parts = [f"{git} git"] + [f"{n} {k}" for k, n in sorted(kinds.items())]
    return {
        "builds": "…" if builds is None else f"{builds} builds",
        "workflow": workflow_source(pipeline).summary,
        "triggers": ", ".join(trigger_parts) + ("" if events is not None else ", …"),
        "variables": f"{len(vars_)} ({encrypted} encrypted)",
        "settings": "name, project, runtime, concurrency",
    }


def settings_rows(pipeline: Mapping[str, Any]) -> list[tuple[str, str]]:
    meta = pipeline.get("metadata") or {}
    spec = pipeline.get("spec") or {}
    labels = meta.get("labels") or {}
    tags = labels.get("tags") if isinstance(labels, Mapping) else None
    runtime = spec.get("runtimeEnvironment") or {}
    concurrency = spec.get("concurrency")
    return [
        ("name", str(meta.get("name", "-"))),
        ("project", str(meta.get("project", "-"))),
        ("id", str(meta.get("id", "-"))),
        ("tags", ", ".join(map(str, tags)) if tags else "-"),
        ("description", str(meta.get("description") or "-")),
        ("workflow source", workflow_source(pipeline).summary),
        ("runtime", str((runtime.get("name") if isinstance(runtime, Mapping) else None) or "-")),
        ("concurrency", "unlimited" if not concurrency else str(concurrency)),
        ("created", str(meta.get("created_at") or "-")),
        ("updated", str(meta.get("updated_at") or "-")),
    ]
