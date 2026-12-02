"""Load the Codefresh API key from a file. The key is never accepted any other way."""

from __future__ import annotations

import os
import re
import stat
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from platformdirs import user_config_path

ENV_TOKEN_FILE = "CFTUI_TOKEN_FILE"  # noqa: S105 - env var name, not a secret
NON_POSIX_FS = frozenset({"drvfs", "9p", "v9fs", "fuse.drvfs"})
KEY_ID_RE = re.compile(r"^([0-9a-f]{24})\.")


class TokenError(Exception):
    """The token file is missing, empty, malformed or unsafe."""


def default_token_path() -> Path:
    return user_config_path("cftui", appauthor=False) / "token"


def resolve_token_path(env: dict[str, str] | None = None) -> Path:
    env = dict(os.environ) if env is None else env
    raw = env.get(ENV_TOKEN_FILE)
    return Path(raw).expanduser() if raw else default_token_path()


def detect_fs_type(path: Path, mounts_file: Path = Path("/proc/mounts")) -> str:
    """Return the filesystem type of the mount that holds *path* ("" if unknown)."""
    try:
        target = str(path.resolve())
        best, best_type = "", ""
        for line in mounts_file.read_text().splitlines():
            parts = line.split()
            if len(parts) < 3:
                continue
            mount_point = parts[1].replace("\\040", " ")
            prefix = mount_point.rstrip("/") + "/"
            if (target == mount_point or target.startswith(prefix)) and len(mount_point) > len(
                best
            ):
                best, best_type = mount_point, parts[2]
        return best_type
    except OSError:
        return ""


class Secret:
    """A string that never shows its value through str(), repr() or format()."""

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        self._value = value

    def reveal(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return "Secret([REDACTED])"

    __str__ = __repr__

    def __format__(self, spec: str) -> str:
        return "[REDACTED]"

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Secret) and other._value == self._value

    def __hash__(self) -> int:
        return hash(self._value)


@dataclass(frozen=True)
class LoadedToken:
    secret: Secret
    path: Path
    warnings: list[str] = field(default_factory=list)

    @property
    def key_id(self) -> str | None:
        match = KEY_ID_RE.match(self.secret.reveal())
        return match.group(1) if match else None


def load_token(
    path: Path | None = None,
    *,
    fs_type: Callable[[Path], str] = detect_fs_type,
) -> LoadedToken:
    path = resolve_token_path() if path is None else path
    if not path.is_file():
        raise TokenError(
            f"token file not found: {path} "
            f"(create it with mode 0600, or set {ENV_TOKEN_FILE} to its path)"
        )

    warnings: list[str] = []
    fs = fs_type(path)
    mode = stat.S_IMODE(path.stat().st_mode)
    if fs in NON_POSIX_FS:
        warnings.append(
            f"token file is on a Windows filesystem ({fs}); permissions cannot be enforced. "
            "Move it into WSL: install -m 600 <file> ~/.config/cftui/token"
        )
    elif mode & 0o077:
        raise TokenError(f"token file must be mode 0600 (found {mode:04o}): {path}")

    try:
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise TokenError("token file is not valid UTF-8") from exc

    value = text.strip()
    if not value:
        raise TokenError("token file is empty")
    if any(ch.isspace() for ch in value):
        raise TokenError("token file must contain exactly one key on one line")
    return LoadedToken(secret=Secret(value), path=path, warnings=warnings)
