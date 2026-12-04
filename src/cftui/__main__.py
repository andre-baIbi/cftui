"""Entry point. The API key is read from a file only — never from arguments."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from typing import NoReturn

from platformdirs import user_state_path

from cftui import __version__
from cftui.api.allowlist import Guard
from cftui.api.audit import AuditLog
from cftui.api.client import CodefreshClient, make_http_client
from cftui.filters import SavedFilters
from cftui.palette import ENV_CONFIG, load_palette
from cftui.redact import Redactor, install_excepthook, setup_debug_log
from cftui.startup import load_startup
from cftui.token import ENV_TOKEN_FILE, TokenError, default_token_path, load_token

USAGE = f"""usage: cftui [--version] [--help]

Read-only, k9s-style terminal UI for Codefresh Classic.

The API key is read from {default_token_path()} (mode 0600),
or from the file named by ${ENV_TOKEN_FILE}. It is never accepted as an argument.

Colors can be changed in ~/.config/cftui/config.toml, or in the file named by
${ENV_CONFIG}. See docs/config.example.toml.
"""

KEY_ARG_MESSAGE = (
    "cftui: the API key must come from the token file "
    f"({default_token_path()} or ${ENV_TOKEN_FILE}); arguments are not accepted.\n"
)


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # Never echo the arguments back: they could contain a key.
        sys.stderr.write(KEY_ARG_MESSAGE)
        sys.stderr.write("run 'cftui --help' for usage\n")
        raise SystemExit(2)

    def format_help(self) -> str:
        return USAGE


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = _Parser(prog="cftui", add_help=True)
    parser.add_argument("--version", action="version", version=f"cftui {__version__}")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    parse_args(sys.argv[1:] if argv is None else argv)

    state_dir = user_state_path("cftui", appauthor=False)
    redactor = Redactor()
    install_excepthook(state_dir, redactor)

    try:
        token = load_token()
    except TokenError as exc:
        sys.stderr.write(f"cftui: {exc}\n")
        return 2
    redactor.add(token.secret.reveal())
    setup_debug_log(state_dir / "debug.log", redactor)
    palette, palette_warnings = load_palette()
    startup, startup_warnings = load_startup()
    filters = SavedFilters(state_dir / "filters.json")

    from cftui.app import CfTui
    from cftui.store.service import DataService

    audit = AuditLog()
    guard = Guard()
    http = make_http_client(token.secret, audit, guard)
    app_ref: list[CfTui] = []

    def on_throttle(active: bool) -> None:
        if app_ref:
            app_ref[0].set_throttled(active)

    client = CodefreshClient(http, guard, on_throttle=on_throttle)
    service = DataService(client, clock=lambda: datetime.now().astimezone())
    app = CfTui(
        service,
        audit,
        key_id=token.key_id,
        warnings=[*token.warnings, *palette_warnings, *startup_warnings],
        redactor=redactor,
        crash_dir=state_dir,
        palette=palette,
        filters=filters,
        splash=startup.splash,
    )
    app_ref.append(app)
    app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
