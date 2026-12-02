"""[write] settings from the same config.toml as the palette."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

from cftui.palette import resolve_config_path


@dataclass(frozen=True)
class WriteSettings:
    # PUT/PATCH resend encrypted values as "*****". Only after tools/probe-write.sh confirmed
    # (in a sandbox) that Codefresh keeps the stored secret may such resources be written.
    masked_values_verified: bool = False


def load_write_settings(path: Path | None = None) -> tuple[WriteSettings, list[str]]:
    path = resolve_config_path() if path is None else path
    if not path.is_file():
        return WriteSettings(), []
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError):
        return WriteSettings(), []  # already reported by the palette loader
    section = data.get("write", {})
    if not isinstance(section, dict):
        return WriteSettings(), ["[write] must be a table"]
    warnings = [f"unknown write setting '{k}'" for k in section if k != "masked_values_verified"]
    value = section.get("masked_values_verified", False)
    if not isinstance(value, bool):
        warnings.append("[write] masked_values_verified must be true or false")
        value = False
    return WriteSettings(masked_values_verified=value), warnings
