"""The [startup] section of the config file (SPL-008).

[startup]
splash = true   # show the cftui logo for 3 seconds when cftui starts (default)
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

from cftui.palette import resolve_config_path


@dataclass(frozen=True)
class Startup:
    splash: bool = True


DEFAULT_STARTUP = Startup()


def load_startup(path: Path | None = None) -> tuple[Startup, list[str]]:
    """Return the startup settings and the warnings for every key or value that was ignored.

    A missing or unreadable file keeps the defaults without a warning: load_palette already
    reports a file that is not valid TOML (SPL-010).
    """
    path = resolve_config_path() if path is None else path
    if not path.is_file():
        return DEFAULT_STARTUP, []
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError):
        return DEFAULT_STARTUP, []
    if "startup" not in data:
        return DEFAULT_STARTUP, []
    section = data["startup"]
    if not isinstance(section, dict):
        return DEFAULT_STARTUP, ["[startup] must be a table"]
    warnings: list[str] = []
    splash = DEFAULT_STARTUP.splash
    for key, value in section.items():
        if key != "splash":
            warnings.append(f"unknown startup key '{key}'")
        elif not isinstance(value, bool):  # 0 and 1 are not booleans in TOML
            warnings.append(f"invalid value for 'startup.splash': {value!r} (use true or false)")
        else:
            splash = value
    return Startup(splash=splash), warnings
