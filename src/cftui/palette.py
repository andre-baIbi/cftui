"""Color palette: Codefresh defaults, optionally changed by a TOML configuration file.

The app background is black and the text is white. The other defaults come from the
official docs site stylesheet
(github.com/codefresh-io/docs.codefresh.io, assets/css/docs.min.css):
navbar #212437, buttons #35384B, inputs #2B2E41, links #11B5A4, table headers #3D7C84,
badge #5FFFBF, muted text #8C91C0, light text #F7F9F9, accents #F57F7F #F78132 #FFE484
#646FD4 #508EEB.

Configuration (~/.config/cftui/config.toml, or the file named by $CFTUI_CONFIG):

    [palette]
    background = "#000000"
    cursor = "#11B5A4"

    [palette.status]
    failed = "#F57F7F"
"""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Any, Final

from platformdirs import user_config_path
from textual.theme import Theme

ENV_CONFIG: Final = "CFTUI_CONFIG"
THEME_NAME: Final = "codefresh"
MIN_TEXT_CONTRAST: Final = 4.5

_HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")

DEFAULT_STATUS: Final[dict[str, str]] = {
    "running": "#508EEB",
    "pending": "#FFE484",
    "delayed": "#FFE484",
    "approval": "#646FD4",
    "success": "#5FFFBF",
    "failed": "#F57F7F",
    "terminated": "#F78132",
    "denied": "#F57F7F",
}
_BOLD_STATUS: Final = frozenset({"running", "failed"})


@dataclass(frozen=True)
class Palette:
    background: str = "#000000"  # screen and even rows
    odd_row: str = "#0B0D17"  # Codefresh navy, near black: contrast 1.08 against black
    surface: str = "#2B2E41"
    panel: str = "#35384B"  # header bar, breadcrumbs, row hover
    primary: str = "#11B5A4"  # log step banners, theme primary
    cursor: str = "#11B5A4"  # selected row
    cursor_text: str = "#212437"
    header: str = "#3D7C84"  # table header
    header_text: str = "#F7F9F9"
    accent: str = "#5FFFBF"  # view title, [RO] badge
    foreground: str = "#FFFFFF"
    muted: str = "#8C91C0"
    error: str = "#F57F7F"
    warning: str = "#FFE484"
    status: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_STATUS))

    def status_style(self, status: str) -> str:
        key = status.lower()  # display statuses: RUNNING, FAILED, APPROVAL, ...
        color = self.status.get(key)
        if color is None:
            return ""
        return f"bold {color}" if key in _BOLD_STATUS else color

    def theme(self) -> Theme:
        return Theme(
            name=THEME_NAME,
            primary=self.primary,
            secondary=self.header,
            accent=self.accent,
            foreground=self.foreground,
            background=self.background,
            surface=self.surface,
            panel=self.panel,
            warning=self.warning,
            error=self.error,
            success=self.status["success"],
            dark=True,
            variables={
                "cf-background": self.background,
                "cf-odd-row": self.odd_row,
                "cf-foreground": self.foreground,
                "cf-header": self.header,
                "cf-header-text": self.header_text,
                "cf-cursor": self.cursor,
                "cf-cursor-text": self.cursor_text,
                "cf-panel": self.panel,
                "cf-accent": self.accent,
                "cf-muted": self.muted,
            },
        )


DEFAULT_PALETTE: Final = Palette()
ROLES: Final = tuple(f.name for f in fields(Palette) if f.name != "status")

TABLE_CSS: Final = """
#table, #table:focus { background: $cf-background; background-tint: 0%; }
#table > .datatable--header,
#table > .datatable--header-hover,
#table > .datatable--header-cursor {
    background: $cf-header; background-tint: 0%; color: $cf-header-text; text-style: bold;
}
#table > .datatable--even-row { background: $cf-background; color: $cf-foreground; }
#table > .datatable--odd-row { background: $cf-odd-row; color: $cf-foreground; }
#table > .datatable--cursor { background: $cf-cursor; color: $cf-cursor-text; text-style: bold; }
#table > .datatable--hover { background: $cf-panel; }
"""


# -- contrast (WCAG 2) ---------------------------------------------------------
def _luminance(hex_color: str) -> float:
    def channel(c: int) -> float:
        v = c / 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = (int(hex_color[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


_TEXT_PAIRS: Final = (
    ("foreground", "background"),
    ("foreground", "odd_row"),
    ("cursor_text", "cursor"),
    ("header_text", "header"),
)


# -- loading -------------------------------------------------------------------
def default_config_path() -> Path:
    return user_config_path("cftui", appauthor=False) / "config.toml"


def resolve_config_path(env: dict[str, str] | None = None) -> Path:
    env = dict(os.environ) if env is None else env
    raw = env.get(ENV_CONFIG)
    return Path(raw).expanduser() if raw else default_config_path()


def _color(value: Any) -> str | None:
    if not isinstance(value, str) or not _HEX.match(value):
        return None
    digits = value[1:]
    if len(digits) == 3:
        digits = "".join(ch * 2 for ch in digits)
    return "#" + digits.upper()


def load_palette(path: Path | None = None) -> tuple[Palette, list[str]]:
    """Return the palette and the warnings for every key or value that was ignored."""
    path = resolve_config_path() if path is None else path
    if not path.is_file():
        return DEFAULT_PALETTE, []
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        return DEFAULT_PALETTE, [
            f"config file is not valid TOML ({exc}); using the default palette"
        ]

    warnings = [
        f"unknown section '{key}'" for key in data if key not in ("palette", "startup", "write")
    ]
    if "write" in data:
        warnings.append(
            "[write] is no longer used: cftui never writes pipelines with encrypted "
            "variables (ADR 0005); remove the section"
        )
    section = data.get("palette", {})
    if not isinstance(section, dict):
        return DEFAULT_PALETTE, [*warnings, "[palette] must be a table"]

    changes: dict[str, str] = {}
    status = dict(DEFAULT_STATUS)
    for key, value in section.items():
        if key == "status" and isinstance(value, dict):
            for name, raw in value.items():
                if name not in DEFAULT_STATUS:
                    warnings.append(f"unknown status '{name}'")
                elif (color := _color(raw)) is None:
                    warnings.append(f"invalid color for 'status.{name}': {raw!r} (use #RRGGBB)")
                else:
                    status[name] = color
        elif key not in ROLES:
            warnings.append(f"unknown palette key '{key}'")
        elif (color := _color(value)) is None:
            warnings.append(f"invalid color for '{key}': {value!r} (use #RRGGBB)")
        else:
            changes[key] = color

    palette = replace(DEFAULT_PALETTE, status=status, **changes)
    for text, back in _TEXT_PAIRS:
        ratio = contrast(getattr(palette, text), getattr(palette, back))
        if ratio < MIN_TEXT_CONTRAST:
            warnings.append(
                f"low contrast: {text} on {back} is {ratio:.1f}:1 "
                f"({MIN_TEXT_CONTRAST}:1 recommended)"
            )
    return palette, warnings
