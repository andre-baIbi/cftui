"""Cached, read-only data access used by the views."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any

from cftui.api.client import CodefreshClient
from cftui.api.errors import ApiError
from cftui.api.models import Build, Pipeline, Project, Step
from cftui.logs.assemble import AssembledLog, assemble
from cftui.spec import Trigger, event_triggers
from cftui.store.freshness import Freshness
from cftui.store.pager import BuildPager

INTERVALS_S: dict[str, float] = {
    "projects": 300,
    "pipelines": 300,
    "builds-active": 5,
    "builds-idle": 30,
    "steps": 5,
    "log": 5,
    "counts": 300,
}


def counts_key(project_id: str) -> str:
    return f"counts:{project_id}"


def builds_key(status: str | None, pipeline_id: str | None) -> str:
    return f"builds:{status or '*'}:{pipeline_id or '*'}"


class DataService:
    def __init__(self, client: CodefreshClient, clock: Callable[[], datetime]) -> None:
        self.client = client
        self.clock = clock
        self.projects: list[Project] = []
        self.pipelines: list[Pipeline] = []
        self.pagers: dict[str, BuildPager] = {}
        self.steps: dict[str, list[Step]] = {}
        self.builds: dict[str, Build] = {}
        self.logs: dict[str, AssembledLog] = {}
        self.freshness: dict[str, Freshness] = {}
        # pipeline id -> all-time build count; None when the API gave no usable total
        self.build_counts: dict[str, int | None] = {}
        # V2: full objects for the pipeline sections and project variables
        self.pipeline_objs: dict[str, Mapping[str, Any]] = {}  # by pipeline name
        self.project_objs: dict[str, Mapping[str, Any]] = {}  # by project id
        self.events: dict[str, list[Trigger] | None] = {}  # by pipeline id; None: failed

    # -- freshness ----------------------------------------------------------
    def fresh(self, key: str, interval_s: float) -> Freshness:
        item = self.freshness.get(key)
        if item is None:
            item = self.freshness[key] = Freshness(interval_s)
        item.interval_s = interval_s
        return item

    def last_success(self) -> datetime | None:
        stamps = [f.last_success for f in self.freshness.values() if f.last_success]
        return max(stamps) if stamps else None

    # -- loaders ------------------------------------------------------------
    async def load_projects(self) -> list[Project]:
        self.projects = sorted(await self.client.list_projects(), key=lambda p: p.name.lower())
        return self.projects

    async def load_pipelines(self) -> list[Pipeline]:
        self.pipelines = sorted(await self.client.list_pipelines(), key=lambda p: p.name.lower())
        return self.pipelines

    def pipelines_for(self, project: Project | None) -> list[Pipeline]:
        if project is None:
            return list(self.pipelines)
        return [
            p
            for p in self.pipelines
            if (p.project_id and p.project_id == project.id)
            or (not p.project_id and p.project == project.name)
        ]

    def resolve_pipeline_ids(self, name: str) -> list[str]:
        """Exact name match only: 'api/deploy' never matches 'api/deploy-legacy'."""
        return [p.id for p in self.pipelines if p.name == name]

    def pager(self, status: str | None, pipeline_id: str | None) -> BuildPager:
        key = builds_key(status, pipeline_id)
        pager = self.pagers.get(key)
        if pager is None:

            async def fetch(page: int, limit: int) -> list[Build]:
                builds = await self.client.list_builds(
                    page=page, limit=limit, status=status, pipeline_id=pipeline_id
                )
                for build in builds:
                    self.builds[build.id] = build
                return builds

            pager = self.pagers[key] = BuildPager(fetch)
        return pager

    async def load_build_counts(self, pipelines: list[Pipeline]) -> None:
        """Count builds for *pipelines* concurrently; a failed count is stored as None."""

        async def one(pipeline: Pipeline) -> None:
            try:
                self.build_counts[pipeline.id] = await self.client.count_builds(pipeline.id)
            except ApiError:
                self.build_counts[pipeline.id] = None

        await asyncio.gather(*(one(p) for p in pipelines))

    async def load_pipeline(self, pipeline: Pipeline) -> Mapping[str, Any]:
        """Full pipeline, its event triggers and its build count (V2 sections)."""
        obj = await self.client.get_pipeline(pipeline.name)
        self.pipeline_objs[pipeline.name] = obj
        try:
            self.events[pipeline.id] = event_triggers(await self.client.event_triggers(pipeline.id))
        except ApiError:
            self.events[pipeline.id] = None
        if pipeline.id not in self.build_counts:
            await self.load_build_counts([pipeline])
        return obj

    async def load_project(self, project_id: str) -> Mapping[str, Any]:
        obj = await self.client.get_project(project_id)
        self.project_objs[project_id] = obj
        return obj

    async def load_steps(self, build_id: str) -> list[Step]:
        self.steps[build_id] = await self.client.get_steps(build_id)
        return self.steps[build_id]

    async def refresh_build(self, build_id: str) -> Build:
        build = await self.client.get_build(build_id)
        self.builds[build_id] = build
        return build

    async def load_log(self, build: Build) -> AssembledLog:
        if build.progress_id is None:
            log = AssembledLog()
        else:
            log = assemble(await self.client.get_finished_log(build.progress_id))
        self.logs[build.id] = log
        return log
