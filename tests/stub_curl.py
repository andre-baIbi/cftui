"""Stand-in for curl used by the probe-write.sh scenarios.

It understands the options the script uses (-X, -H, -o, -w, --data-binary @file) and plays
the Codefresh endpoints from a state directory ($STUB_DIR):
  state.json  {"projects": {...}, "pipelines": {name: obj}, "secrets": {...}, "mode": ...}
  calls.jsonl one line per call: {"argv": [...], "method": ..., "url": ...}
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit


def main(argv: list[str]) -> int:
    state_dir = Path(os.environ["STUB_DIR"])
    state_file = state_dir / "state.json"
    state = json.loads(state_file.read_text())
    method, out, fmt, body, url = "GET", None, "", None, ""
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "-X":
            method = argv[i + 1]
            i += 2
        elif arg in ("-H", "-o", "-w", "--data-binary"):
            value = argv[i + 1]
            if arg == "-o":
                out = value
            elif arg == "-w":
                fmt = value
            elif arg == "--data-binary":
                body = Path(value[1:]).read_text()
            i += 2
        elif arg.startswith("-"):
            i += 1
        else:
            url = arg
            i += 1
    with (state_dir / "calls.jsonl").open("a") as fh:
        fh.write(json.dumps({"argv": argv, "method": method, "url": url}) + "\n")

    parts = urlsplit(url)
    path, query = parts.path, parse_qs(parts.query)
    status, payload = 404, {"message": "not found"}
    if path.startswith("/api/projects/name/"):
        name = path.rsplit("/", 1)[-1]
        project = state["projects"].get(name)
        if project:
            status, payload = 200, project
    elif path == "/api/pipelines":
        docs = [
            p
            for p in state["pipelines"].values()
            if p["metadata"]["projectId"] == query.get("projectId", [""])[0]
        ]
        status, payload = 200, {"docs": docs}
    elif path.startswith("/api/pipelines/"):
        name = unquote(path[len("/api/pipelines/") :])
        pipeline = state["pipelines"].get(name)
        if pipeline is not None and method == "GET":
            status, payload = 200, json.loads(json.dumps(pipeline))
            if "decryptVariables" in query:
                for v in payload["spec"]["variables"]:
                    if v.get("encrypted"):
                        v["value"] = state["secrets"].get(f"{name}:{v['key']}", "*****")
        elif pipeline is not None and method == "PUT":
            sent = json.loads(body or "{}")
            current = pipeline["metadata"].get("revision", 1)
            refused = state.get("refuse_writes")
            if refused or sent.get("metadata", {}).get("revision", current) != current:
                status, payload = 400, {"message": refused or "revision mismatch"}
                state_file.write_text(json.dumps(state))
                if out:
                    Path(out).write_text(json.dumps(payload))
                sys.stdout.write(str(status))
                return 0
            sent["metadata"]["revision"] = current + 1
            for v in sent["spec"]["variables"]:
                if v.get("encrypted"):
                    key = f"{name}:{v['key']}"
                    if v["value"] != "*****" or state["mode"] == "lose":
                        state["secrets"][key] = v["value"]
                    v["value"] = "*****"
            state["pipelines"][name] = sent
            status, payload = 200, sent
    elif path.startswith("/api/hermes/triggers/pipeline/"):
        status, payload = 200, []
    state_file.write_text(json.dumps(state))
    if out:
        Path(out).write_text(json.dumps(payload))
    if "%{http_code}" in fmt:
        sys.stdout.write(str(status))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
