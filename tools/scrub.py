"""Make sanitized test fixtures from probe output.

Usage: python tools/scrub.py <probes-out dir> <fixtures dir>

Redacts values of sensitive keys, strips query strings from URLs, and replaces e-mail
addresses. Review the output before committing it.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

SENSITIVE_KEY = re.compile(
    r"(?i)(token|secret|password|auth|cookie|signature|apikey|api_key|value|email|avatar)"
)
URL = re.compile(r"https?://[^\s\"?]+\?[^\s\"]*")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


def scrub(node: Any, key: str = "") -> Any:
    if isinstance(node, dict):
        return {k: scrub(v, k) for k, v in node.items()}
    if isinstance(node, list):
        return [scrub(v, key) for v in node]
    if isinstance(node, str):
        if SENSITIVE_KEY.search(key):
            return "[REDACTED]"
        text = URL.sub(lambda m: m.group(0).split("?")[0] + "?[REDACTED]", node)
        return EMAIL.sub("user@example.com", text)
    return node


def main(src: Path, dst: Path) -> int:
    dst.mkdir(parents=True, exist_ok=True)
    for path in sorted(src.glob("*.json")):
        try:
            data = json.loads(path.read_text())
        except json.JSONDecodeError:
            print(f"skip (not JSON): {path.name}")
            continue
        (dst / path.name).write_text(json.dumps(scrub(data), indent=2) + "\n")
        print(f"wrote {dst / path.name}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        raise SystemExit(2)
    raise SystemExit(main(Path(sys.argv[1]), Path(sys.argv[2])))
