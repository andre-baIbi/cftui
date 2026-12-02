"""In-memory Codefresh Classic double served through respx.

It answers only the read endpoints the app uses and records every request that
reaches the network. Data shapes follow the official CLI/SDK usage.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import respx

API = "https://g.codefresh.io"
LOG_HOST = "storage.example.com"
KEY = "65a1b2c3d4e5f60718293a4b.SECRETVALUE"
BASE_TIME = datetime(2026, 12, 2, 13, 0, 0, tzinfo=UTC)


def oid(seed: int | str) -> str:
    return hashlib.sha256(str(seed).encode()).hexdigest()[:24]


class UnexpectedError(Exception):
    """Simulates a library bug that dumps the request headers into its message."""

    def __init__(self, request: httpx.Request) -> None:
        super().__init__(f"boom: headers={dict(request.headers)}")
        self.request = request


@dataclass
class FakeCodefresh:
    projects: list[dict[str, Any]] = field(default_factory=list)
    pipelines: list[dict[str, Any]] = field(default_factory=list)
    builds: list[dict[str, Any]] = field(default_factory=list)
    contexts: dict[str, list[Any]] = field(default_factory=dict)
    progress: dict[str, dict[str, Any]] = field(default_factory=dict)
    logs: dict[str, bytes] = field(default_factory=dict)
    failures: dict[str, list[Any]] = field(default_factory=lambda: defaultdict(list))
    headers: dict[str, dict[str, str]] = field(default_factory=dict)
    requests: list[httpx.Request] = field(default_factory=list)
    holds: dict[str, asyncio.Event] = field(default_factory=dict)
    secrets: dict[tuple[str, str], str] = field(default_factory=dict)
    hermes: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    no_total: set[str] = field(default_factory=set)  # pipeline ids without "total"
    user: dict[str, Any] = field(
        default_factory=lambda: {"userName": "abalbi", "activeAccountName": "sandbox"}
    )

    # -- builders -------------------------------------------------------------
    def add_project(self, name: str, tags: list[str] | None = None) -> str:
        existing = next((p for p in self.projects if p["projectName"] == name), None)
        if existing is not None:
            existing["tags"] = tags or []
            return str(existing["id"])
        pid = oid(f"p{name}")
        self.projects.append({"id": pid, "projectName": name, "tags": tags or []})
        return pid

    def add_pipeline(
        self, name: str, project: str | None = None, tags: list[str] | None = None
    ) -> str:
        project = project or name.split("/")[0]
        project_id = next((p["id"] for p in self.projects if p["projectName"] == project), "")
        if not project_id:
            project_id = self.add_project(project)
        pipe_id = oid(f"pl{name}")
        self.pipelines.append(
            {
                "metadata": {
                    "id": pipe_id,
                    "name": name,
                    "project": project,
                    "projectId": project_id,
                    "labels": {"tags": tags or []},
                },
                "spec": {
                    "variables": [],
                    "triggers": [],
                    "steps": {"hello": {"image": "alpine", "commands": ["echo hi"]}},
                },
            }
        )
        return pipe_id

    # -- V2 builders ----------------------------------------------------------
    def pipeline(self, name: str) -> dict[str, Any]:
        found = next((p for p in self.pipelines if p["metadata"]["name"] == name), None)
        if found is None:
            self.add_pipeline(name)
            found = self.pipelines[-1]
        return found

    def project(self, name: str) -> dict[str, Any]:
        if not any(p["projectName"] == name for p in self.projects):
            self.add_project(name)
        return next(p for p in self.projects if p["projectName"] == name)

    def _vars(self, owner: str, text: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for pair in [t.strip() for t in text.split(",") if t.strip()]:
            key, _, value = pair.partition("=")
            if value == "*":
                self.secrets[(owner, key)] = f"secret-of-{key}"
                out.append({"key": key, "value": "*****", "encrypted": True})
            else:
                out.append({"key": key, "value": value})
        return out

    def set_pipeline_variables(self, name: str, text: str) -> None:
        self.pipeline(name)["spec"]["variables"] = self._vars(name, text)

    def set_project_variables(self, name: str, text: str) -> None:
        self.project(name)["variables"] = self._vars(f"project:{name}", text)

    def add_git_trigger(self, pipeline: str, name: str, repo: str) -> None:
        self.pipeline(pipeline)["spec"]["triggers"].append(
            {
                "name": name,
                "type": "git",
                "repo": repo,
                "events": ["push.heads"],
                "branchRegex": "/.*/gi",
                "provider": "github",
                "disabled": False,
            }
        )

    def add_cron_trigger(self, pipeline: str, expression: str) -> str:
        pid = self.pipeline(pipeline)["metadata"]["id"]
        event = f"cron:codefresh:{expression}:nightly:{oid('cron' + expression)}"
        self.hermes.setdefault(pid, []).append({"event": event, "pipeline": pid})
        return event

    def set_template(self, pipeline: str, path: str, repo: str, revision: str) -> None:
        spec = self.pipeline(pipeline)["spec"]
        spec.pop("steps", None)
        spec["specTemplate"] = {
            "location": "git",
            "repo": repo,
            "path": path,
            "revision": revision,
            "context": "github",
        }

    def bodies(self, method: str, path: str) -> list[Any]:
        return [
            json.loads(r.content)
            for r in self.requests
            if r.method == method and r.url.path == path and r.content
        ]

    def add_build(
        self,
        name: str,
        pipeline: str,
        status: str = "success",
        *,
        minutes_ago: int = 10,
        branch: str = "main",
        steps: list[tuple[str, str, list[str]]] | None = None,
        created: datetime | None = None,
        committer: str | None = "maria",
        executor: str | None = "andre",
    ) -> str:
        pipe = next(p for p in self.pipelines if p["metadata"]["name"] == pipeline)
        build_id = oid(f"b{name}")
        progress_id = oid(f"pr{name}")
        created = (created or BASE_TIME - timedelta(minutes=minutes_ago)).astimezone(UTC)
        finished = None if status in ("running", "pending") else created + timedelta(minutes=3)
        self.builds.append(
            {
                "id": build_id,
                "status": status,
                "pipelineName": pipeline,
                "serviceId": pipe["metadata"]["id"],
                "branchName": branch,
                "revision": (name.encode().hex() + "abcdef0123456789")[:40],
                "trigger": "build",
                "created": created.isoformat(),
                "started": (created + timedelta(seconds=4)).isoformat(),
                "finished": finished.isoformat() if finished else None,
                "progress": progress_id,
                "commitAuthor": committer,
                "userName": executor,
            }
        )
        self.builds.sort(key=lambda b: b["created"], reverse=True)
        steps = steps or [("main_clone", "success", ["cloning…"]), ("build", "success", ["ok"])]
        self.set_steps(build_id, created, steps)
        self.set_log(name, steps, finished=finished is not None)
        return build_id

    def set_steps(
        self, build_id: str, created: datetime, steps: list[tuple[str, str, list[str]]]
    ) -> None:
        metadata = {}
        for index, (step, status, _lines) in enumerate(steps):
            start = created + timedelta(seconds=10 + index * 30)
            metadata[step] = {
                "status": status,
                "startTimestamp": start.isoformat(),
                "finishTimestamp": (start + timedelta(seconds=20)).isoformat()
                if status != "running"
                else None,
                "totalTime": 20000 if status != "running" else None,
                "maxAttempts": 1,
                "currentAttempt": 1,
            }
        self.contexts[build_id] = [{"context": {"stepsMetadata": metadata}}]

    def set_log(
        self,
        name: str,
        steps: list[tuple[str, str, list[str]]],
        *,
        finished: bool = True,
        query: str = "X-Goog-Expires=600&X-Goog-Signature=SIG123",
        order: list[int] | None = None,
    ) -> None:
        progress_id = oid(f"pr{name}")
        if not finished:
            self.progress[progress_id] = {"location": {"type": "firebase"}}
            return
        url = f"https://{LOG_HOST}/logs/{progress_id}.json?{query}"
        self.progress[progress_id] = {"location": {"type": "url", "url": url}}
        base = BASE_TIME - timedelta(hours=1)
        doc_steps = [
            {
                "name": step,
                "status": status,
                "logs": [line + "\n" for line in lines],
                "creationTimeStamp": (base + timedelta(seconds=i)).isoformat(),
            }
            for i, (step, status, lines) in enumerate(steps)
        ]
        if order is not None:
            doc_steps = [doc_steps[i] for i in order]
        self.logs[f"/logs/{progress_id}.json"] = json.dumps({"steps": doc_steps}).encode()

    def short_sha(self, name: str) -> str:
        return (name.encode().hex() + "abcdef0123456789")[:7]

    def build_id(self, name: str) -> str:
        return oid(f"b{name}")

    def finish(self, name: str, status: str = "success") -> None:
        build_id = self.build_id(name)
        build = next(b for b in self.builds if b["id"] == build_id)
        build["status"] = status
        build["finished"] = (BASE_TIME + timedelta(minutes=1)).isoformat()

    def fail(self, path: str, *outcomes: Any) -> None:
        """Queue outcomes (status code, exception class or 'unexpected') for *path*."""
        self.failures[path].extend(outcomes)

    def sent(self, path: str | None = None) -> list[httpx.Request]:
        return [r for r in self.requests if path is None or r.url.path == path]

    # -- router ---------------------------------------------------------------
    def hold(self, path: str) -> None:
        """Hold every response for *path* until release() is called."""
        self.holds[path] = asyncio.Event()

    def release(self, path: str) -> None:
        self.holds.pop(path).set()

    def router(self) -> respx.MockRouter:
        router = respx.MockRouter(assert_all_called=False, assert_all_mocked=True)
        router.route(host="g.codefresh.io").mock(side_effect=self._api)
        router.route(host=LOG_HOST).mock(side_effect=self._log)
        return router

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.router().async_handler)

    def _queued(self, request: httpx.Request) -> httpx.Response | None:
        pipeline = request.url.params.get("pipeline")
        queue = self.failures.get(f"{request.url.path}#pipeline={pipeline}") if pipeline else None
        if not queue:
            queue = self.failures.get(f"{request.method} {request.url.path}")
        if not queue and request.method == "GET":
            queue = self.failures.get(request.url.path)
        if not queue:
            return None
        outcome = queue.pop(0)
        if outcome == "unexpected":
            raise UnexpectedError(request)
        if isinstance(outcome, type) and issubclass(outcome, Exception):
            raise outcome("simulated", request=request)
        headers = self.headers.get(f"{request.url.path}:{outcome}", {})
        return httpx.Response(int(outcome), json={"message": "simulated"}, headers=headers)

    async def _api(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        queued = self._queued(request)  # queued failures are answered before any hold
        if queued is not None:
            return queued
        gate = self.holds.get(request.url.path)
        if gate is not None:
            await gate.wait()
        path, params = request.url.path, request.url.params
        v2 = self._v2(request, path)
        if v2 is not None:
            return v2
        if path == "/api/user":
            return httpx.Response(200, json=self.user)
        if path.startswith("/api/auth/key/"):
            return httpx.Response(200, json={"scopes": ["project", "pipeline", "build"]})
        if path == "/api/projects":
            return httpx.Response(200, json={"projects": self._slice(self.projects, params)})
        if path == "/api/pipelines":
            return httpx.Response(200, json={"docs": self._slice(self.pipelines, params)})
        if path == "/api/workflow":
            items = self.builds
            if params.get("status"):
                items = [b for b in items if b["status"] == params["status"]]
            if params.get("pipeline"):
                items = [b for b in items if b["serviceId"] == params["pipeline"]]
            limit, page = int(params.get("limit", 25)), int(params.get("page", 1))
            docs = items[(page - 1) * limit : page * limit]
            body: dict[str, Any] = {"docs": docs, "total": len(items)}
            if params.get("pipeline") in self.no_total:
                del body["total"]
            return httpx.Response(200, json={"workflows": body})
        if path.startswith("/api/builds/"):
            build = next((b for b in self.builds if b["id"] == path.rsplit("/", 1)[-1]), None)
            return httpx.Response(200, json=build) if build else httpx.Response(404, json={})
        if path.endswith("/context-revision"):
            return httpx.Response(200, json=self.contexts.get(path.split("/")[3], []))
        if path.startswith("/api/progress/"):
            prog = self.progress.get(path.rsplit("/", 1)[-1])
            return httpx.Response(200, json=prog) if prog else httpx.Response(404, json={})
        return httpx.Response(404, json={"message": "not in fake"})

    def _store_vars(self, owner: str, sent: list[Any]) -> list[dict[str, Any]]:
        stored = []
        for item in sent:
            item = dict(item)
            if item.get("encrypted"):
                if item.get("value") != "*****":  # a new secret value
                    self.secrets[(owner, item["key"])] = item["value"]
                item["value"] = "*****"
            stored.append(item)
        return stored

    def _v2(self, request: httpx.Request, path: str) -> httpx.Response | None:
        method = request.method
        if path.startswith("/api/pipelines/"):
            name = path[len("/api/pipelines/") :]
            found = next((p for p in self.pipelines if p["metadata"]["name"] == name), None)
            if found is None:
                return httpx.Response(404, json={"message": "pipeline not found"})
            if method == "GET":
                return httpx.Response(200, json=found)
            if method == "PUT":
                body = json.loads(request.content)
                body["spec"]["variables"] = self._store_vars(
                    name, body["spec"].get("variables", [])
                )
                found.clear()
                found.update(body)
                return httpx.Response(200, json=found)
        if path.startswith("/api/projects/") and method in ("GET", "PATCH"):
            pid = path.rsplit("/", 1)[-1]
            project = next((p for p in self.projects if p["id"] == pid), None)
            if project is None:
                return httpx.Response(404, json={"message": "project not found"})
            if method == "PATCH":
                body = json.loads(request.content)
                project["variables"] = self._store_vars(
                    f"project:{project['projectName']}", body.get("variables", [])
                )
            return httpx.Response(200, json=project)
        if path.startswith("/api/hermes/triggers/pipeline/"):
            return httpx.Response(200, json=self.hermes.get(path.rsplit("/", 1)[-1], []))
        if path.startswith("/api/hermes/triggers/") and method == "DELETE":
            event, pid = path[len("/api/hermes/triggers/") :].rsplit("/", 1)
            before = self.hermes.get(pid, [])
            self.hermes[pid] = [t for t in before if t["event"] != event]
            return httpx.Response(200, json={})
        return None

    def _log(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        body = self.logs.get(request.url.path)
        if body is None:
            return httpx.Response(404)
        return httpx.Response(200, content=body, headers={"Content-Type": "application/json"})

    @staticmethod
    def _slice(items: list[dict[str, Any]], params: httpx.QueryParams) -> list[dict[str, Any]]:
        limit, offset = int(params.get("limit", 100)), int(params.get("offset", 0))
        return items[offset : offset + limit]
