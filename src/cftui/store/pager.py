"""Build list paging with de-duplication.

New builds shift server-side pages while the user pages forward; a build can then be
returned twice. The pager keeps the first occurrence and the original order.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from cftui.api.models import Build

FetchPage = Callable[[int, int], Awaitable[list[Build]]]


class BuildPager:
    def __init__(self, fetch: FetchPage, page_size: int = 25) -> None:
        self._fetch = fetch
        self.page_size = page_size
        self.items: list[Build] = []
        self._ids: set[str] = set()
        self.pages_loaded = 0
        self.exhausted = False

    async def reload(self) -> list[Build]:
        """Reload page 1 and keep already-loaded deeper rows (refresh in place)."""
        first = await self._fetch(1, self.page_size)
        fresh_ids = {b.id for b in first}
        tail = [b for b in self.items if b.id not in fresh_ids] if self.pages_loaded > 1 else []
        self.items = list(first) + tail
        self._ids = {b.id for b in self.items}
        self.pages_loaded = max(self.pages_loaded, 1)
        if self.pages_loaded == 1:
            self.exhausted = len(first) < self.page_size
        return self.items

    async def load_more(self) -> list[Build]:
        if self.exhausted:
            return []
        page = self.pages_loaded + 1
        batch = await self._fetch(page, self.page_size)
        added = [b for b in batch if b.id not in self._ids]
        self.items.extend(added)
        self._ids.update(b.id for b in added)
        self.pages_loaded = page
        if len(batch) < self.page_size:
            self.exhausted = True
        return added
