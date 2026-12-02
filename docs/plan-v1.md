# cftui v1 plan

Status: implemented in 0.1.0 · Date: 2026-12-02

## Goal

Read-only, minimal, k9s-style TUI for Codefresh Classic. It addresses three pain points:
UI latency, imprecise filters, and logs that are hard to read.

## Decisions on the phase 1 research

| # | Research item | v1 decision | Reason |
|---|---|---|---|
| 1 | Live logs (Firebase/websocket) | Out. A running build shows its steps by polling; the full log loads when it finishes. | Undocumented transport; credentials in URLs |
| 2 | Allow-list "loaded from configuration" | Code constant | Configuration could widen it |
| 3 | RO-007 "block keys with write scopes" | Dropped. `who-am-i` shows the scopes for information. | Scopes are per resource; write cannot be detected |
| 4 | Token on `/mnt/c` | Copy into WSL with mode 0600; warn on drvfs | Permissions cannot be enforced on drvfs |
| 5 | Builds filtered by project | Blocked on probe P9 | Fan-out costs one request per pipeline |
| 6 | PT/EN mirrored features | EN only | Double maintenance, no extra risk covered |
| 7 | Log export | Out | No sensitive files on disk |
| 8 | Metrics dashboard | Out; QUEUE and RUN columns only | Fields already in `/workflow` |
| 9 | Path parameters | Typed `{oid}` = 24 hex | `/builds/{oid}` must not match `/builds/rebuild/<id>` |

## Scope

**In:**
- Projects → pipelines → builds → steps → log.
- Server-side filters for status and pipeline ID.
- Local fuzzy filter.
- Finished log: step-ordered, searchable, sanitized.
- Steps of a running build, by polling.
- Per-view freshness indicator.
- `api-calls` audit view.
- Read-only guarantee in the transport.

**Out:** every mutation, live streaming, GraphQL/GitOps, `contexts`, `annotations`, `decrypt*`
parameters, export, multiple accounts, metric aggregates.

## Stack

- Python ≥ 3.12, uv
- Textual 8, httpx 0.29, rapidfuzz 3, platformdirs 4
- Tests: pytest-bdd 9, respx, pytest-asyncio
- Quality: ruff, mypy (strict)

## Commands

| Full name | Alias | Full name | Alias |
|---|---|---|---|
| projects | pj | api-calls | ac |
| pipelines | pp | who-am-i | me |
| builds | b | help | h |
| steps | st | quit | q |
| logs | l | | |

## BDD coverage

| Tag | Feature file | Notes |
|---|---|---|
| RO-001, RO-002, RO-004, RO-005 | `read_only.feature` | RO-003 (approve/deny) is covered by the RO-001 examples; RO-006 is merged into RO-002 |
| KEY-001, KEY-002, KEY-004, KEY-005, KEY-009, KEY-010 | `keys.feature` | KEY-003 is covered by KEY-010 |
| FR-001, FR-002, FR-003, ERR-401, ERR-403, ERR-429, ERR-5XX, ERR-TO | `freshness_errors.feature` | |
| NAV-001 … NAV-004 | `navigation.feature` | |
| SRCH-001, FLT-001, FLT-002, PAG-001, PAG-003 | `search_filters_paging.feature` | |
| LOG-001, 002, 004, 005 (@perf), 008, 009, 011 | `logs.feature` | |
| UI-001 … UI-005 | `tables.feature` | Added in 0.2.0: tags, short pipeline names, loading screen, complete rows |
| MET-002, MET-003 | `tests/unit/test_core.py` | |

## Next (v1.1 candidates)

1. Run `tools/probe.sh` against the sandbox. Replace the fake shapes with scrubbed fixtures.
2. Builds per project, if P9 confirms that `pipeline` accepts several IDs.
3. Live logs, as a separate opt-in. This needs ADR 0003 revisited first.
4. A contract check (CON-001) that compares sandbox responses with the fixtures.
