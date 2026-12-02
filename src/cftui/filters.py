"""Saved "/" filters: one default filter per screen, stored in a local JSON file.

Keys identify a screen: "projects", "pipelines:<project>" ("pipelines:*" for the global
list), "builds:<pipeline>" ("builds:*" for all builds). The file holds no secrets but is
written with mode 0600 like every file cftui writes.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Final

from platformdirs import user_state_path

FILE_VERSION: Final = 1


def default_filters_path() -> Path:
    return user_state_path("cftui", appauthor=False) / "filters.json"


def label_for(key: str) -> str:
    """Human label of a key: "pipelines:api" -> "pipelines(api)"."""
    view, _, scope = key.partition(":")
    if not scope:
        return view
    return f"{view}({'all' if scope == '*' else scope})"


class SavedFilters:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or default_filters_path()
        self.warnings: list[str] = []
        self._filters: dict[str, str] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.is_file():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self.warnings.append(
                f"saved filters file is not valid JSON ({self.path}); it is replaced on the "
                "next save"
            )
            return
        filters = data.get("filters") if isinstance(data, dict) else None
        if not isinstance(filters, dict):
            self.warnings.append("saved filters file has no 'filters' object; ignored")
            return
        self._filters = {str(k): str(v) for k, v in filters.items() if str(v).strip()}

    def get(self, key: str) -> str | None:
        return self._filters.get(key)

    def items(self) -> list[tuple[str, str]]:
        return sorted(self._filters.items())

    def set(self, key: str, text: str) -> None:
        self._filters[key] = text
        self._write()

    def remove(self, key: str) -> bool:
        if key not in self._filters:
            return False
        del self._filters[key]
        self._write()
        return True

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        payload = json.dumps(
            {"version": FILE_VERSION, "filters": self._filters}, indent=2, sort_keys=True
        )
        fd, tmp = tempfile.mkstemp(prefix=".filters-", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload + "\n")
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
