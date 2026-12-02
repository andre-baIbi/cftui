"""State-transition and boundary tests for freshness and token helpers."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from cftui.store.freshness import Freshness
from cftui.token import detect_fs_type, resolve_token_path

T0 = datetime(2026, 12, 2, 13, 0, tzinfo=UTC)


def test_freshness_state_transitions() -> None:
    f = Freshness(interval_s=10)
    assert f.state(T0) == "LOADING" and f.label(T0) == "loading…" and f.due(T0)
    f.start(T0)
    assert f.state(T0) == "REFRESHING" and not f.due(T0)
    f.succeed(T0)
    assert f.state(T0) == "FRESH"
    assert f.label(T0 + timedelta(seconds=3)) == "updated 13:00:00 (3s)"
    f.start(T0 + timedelta(seconds=10))
    assert f.label(T0 + timedelta(seconds=10)).endswith("· refreshing")
    f.fail("timeout")
    assert f.state(T0 + timedelta(seconds=10)) == "STALE"
    f.succeed(T0 + timedelta(seconds=11))
    assert f.state(T0 + timedelta(seconds=11)) == "FRESH"


@pytest.mark.parametrize(
    ("age_s", "stale"),
    [(29, False), (30, False), (31, True)],  # boundary at 3 x interval
)
def test_stale_boundary(age_s: int, stale: bool) -> None:
    f = Freshness(interval_s=10)
    f.succeed(T0)
    assert f.is_stale(T0 + timedelta(seconds=age_s)) is stale


@pytest.mark.parametrize(("age_s", "due"), [(9, False), (10, True)])
def test_due_boundary(age_s: int, due: bool) -> None:
    f = Freshness(interval_s=10)
    f.start(T0)
    f.succeed(T0)
    assert f.due(T0 + timedelta(seconds=age_s)) is due


def test_never_loaded_failure_label() -> None:
    f = Freshness(interval_s=10)
    f.start(T0)
    f.fail("503 Service Unavailable")
    assert f.label(T0) == "STALE · never loaded · 503 Service Unavailable"


def test_detect_fs_type_uses_longest_mount_prefix(tmp_path: Path) -> None:
    mounts = tmp_path / "mounts"
    mounts.write_text(
        "/dev/sdc / ext4 rw 0 0\n"
        "C:\\134 /mnt/c 9p rw 0 0\n"
        "drvfs /mnt/c/Users drvfs rw 0 0\n"
        "broken-line\n"
    )
    assert detect_fs_type(Path("/mnt/c/Users/abalbi/cf_token.txt"), mounts) == "drvfs"
    assert detect_fs_type(Path("/mnt/c/tmp/x"), mounts) == "9p"
    assert detect_fs_type(Path("/home/andre/.config/cftui/token"), mounts) == "ext4"
    assert detect_fs_type(Path("/x"), tmp_path / "missing") == ""


def test_token_path_resolution(tmp_path: Path) -> None:
    assert resolve_token_path({"CFTUI_TOKEN_FILE": "~/t"}) == Path("~/t").expanduser()
    assert resolve_token_path({}).name == "token"


def test_saved_filters_file_shapes(tmp_path: Path) -> None:
    from cftui.filters import SavedFilters, label_for

    path = tmp_path / "filters.json"
    path.write_text('{"version": 1}')
    assert SavedFilters(path).warnings == ["saved filters file has no 'filters' object; ignored"]
    path.write_text('{"version": 1, "filters": {"projects": "web", "builds:*": "  "}}')
    saved = SavedFilters(path)
    assert saved.items() == [("projects", "web")] and saved.warnings == []
    assert saved.remove("missing") is False
    assert label_for("builds:*") == "builds(all)" and label_for("projects") == "projects"
