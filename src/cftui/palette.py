"""Codefresh palette, taken from the official docs site stylesheet
(github.com/codefresh-io/docs.codefresh.io, assets/css/docs.min.css):

- navbar background #212437, buttons #35384B, inputs #2B2E41, dividers #3F4255
- links and active items #11B5A4, table headers #3D7C84, badge #5FFFBF
- muted text #8C91C0, light text #F7F9F9
- code highlight accents #F57F7F, #F78132, #FFE484, #646FD4, #508EEB
"""

from __future__ import annotations

from typing import Final

from textual.theme import Theme

NAVY: Final = "#212437"  # background, even rows
NAVY_ALT: Final = "#262A3E"  # odd rows: contrast 1.08 against NAVY (subtle, like a spreadsheet)
SURFACE: Final = "#2B2E41"
PANEL: Final = "#35384B"
DIVIDER: Final = "#3F4255"
TEAL: Final = "#11B5A4"  # primary: cursor, banners
TEAL_DARK: Final = "#3D7C84"  # table header
MINT: Final = "#5FFFBF"  # accent: success, read-only badge
MUTED: Final = "#8C91C0"
LIGHT: Final = "#F7F9F9"  # foreground
CORAL: Final = "#F57F7F"  # error, failed
ORANGE: Final = "#F78132"  # terminated
YELLOW: Final = "#FFE484"  # warning, pending
PURPLE: Final = "#646FD4"  # approval
BLUE: Final = "#508EEB"  # running

CODEFRESH_THEME: Final = Theme(
    name="codefresh",
    primary=TEAL,
    secondary=TEAL_DARK,
    accent=MINT,
    foreground=LIGHT,
    background=NAVY,
    surface=SURFACE,
    panel=PANEL,
    warning=YELLOW,
    error=CORAL,
    success=MINT,
    dark=True,
)

STATUS_COLORS: Final[dict[str, str]] = {
    "RUNNING": f"bold {BLUE}",
    "PENDING": YELLOW,
    "DELAYED": YELLOW,
    "APPROVAL": PURPLE,
    "SUCCESS": MINT,
    "FAILED": f"bold {CORAL}",
    "TERMINATED": ORANGE,
    "DENIED": CORAL,
}

TABLE_CSS: Final = f"""
#table, #table:focus {{ background: {NAVY}; background-tint: 0%; }}
#table > .datatable--header,
#table > .datatable--header-hover,
#table > .datatable--header-cursor {{
    background: {TEAL_DARK}; background-tint: 0%; color: {LIGHT}; text-style: bold;
}}
#table > .datatable--even-row {{ background: {NAVY}; color: {LIGHT}; }}
#table > .datatable--odd-row {{ background: {NAVY_ALT}; color: {LIGHT}; }}
#table > .datatable--cursor {{ background: {TEAL}; color: {NAVY}; text-style: bold; }}
#table > .datatable--hover {{ background: {PANEL}; }}
"""
