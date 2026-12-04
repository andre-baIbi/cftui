# cftui plan (v1, V2)

Status: v1 implemented in 0.1.0 · V2 (writes) in 2.0.0, see ADR 0004 · variables view only in 2.1.0, see ADR 0005 · Date: 2026-12-02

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
| BLD-001 … BLD-004 | `builds_columns.feature` | 0.3.0: committer, executor, relative date, filter by date/person |
| PAL-001 … PAL-005 | `palette.feature` | 0.3.0: Codefresh theme, subtle zebra rows, measured contrast |
| PL-001 … PL-007 | `build_counts.feature` | 0.4.0: BUILDS column inside a project (all-time, cached 5 min) |
| PAL-006, PAL-007 | `palette.feature` | 2.2.0: black background, white text (tables, title, logs); cursor keeps Codefresh teal |
| CFG-001 … CFG-012 | `palette_config.feature` | 0.4.0: palette from `config.toml`, warnings, contrast check; CFG-012 (2.1.0) leftover `[write]` |
| RW-001 … RW-009 | `write_mode.feature` | V2: read + write mode, banner, confirmation, write allow-list |
| PIPE-001 … PIPE-005 | `pipeline_menu.feature` | V2: pipeline section selector (builds, workflow, triggers, variables, settings) |
| VAR-001, VAR-002, VAR-010, VAR-011 | `variables.feature` | 2.1.0: variables are view only (ADR 0005); VAR-003 … VAR-009 removed with the editing feature |
| VAR-012 … VAR-021 | `variables_sort.feature` | 2.3.0: `s` sorts the variables by name (case ignored) or back to the original order; screen only, no request |
| SPL-001 … SPL-011 | `splash.feature` | 2.4.0: splash screen with the cftui logo for 3 s (data loads behind it; key or click closes it; size fallback); `[startup] splash` |
| TRG-001 … TRG-006, YAML-001 … YAML-007 | `triggers_workflow.feature` | V2: triggers and workflow YAML (view, edit in $EDITOR) |
| PRB-001 … PRB-007 | `probe_write.feature` | V2: tools/probe-write.sh against a curl stand-in (KEPT / LOST, sandbox only, key never in argv) |
| SF-001 … SF-014 | `saved_filters.feature` | 0.5.0: saved default filter per screen (`:save-filter`, `:clear-filter`, `:filters`) |
| RO-009, VIEW-001, PAG-004, NAV-005 … NAV-008, FR-004, LOG-012, SRCH-003, KEY-011 | `views.feature`, `keys.feature` | 0.3.0: behaviours that had no scenario before |
| MET-002, MET-003 | `tests/unit/test_core.py` | |

## Test techniques

Every feature has at least one scenario.

| Technique | Where |
|---|---|
| Decision table | BLD-002 (committer/executor field fallback), RO-001 (allow-list) |
| Equivalence classes (config) | CFG-004 (invalid colors), CFG-005 (unknown keys) |
| Golden file | CFG-011 (`docs/config.example.toml` equals the defaults) |
| Boundary values | PL-007 (299 / 300 s cache), BLD-003 (midnight, 7-day window, year change), FR-004 (refresh intervals), `test_state.py` (stale at 3× interval) |
| Equivalence classes | KEY-010 (token file contents), ERR-5XX (retryable status codes) |
| State transitions | UI-004 (loading → data, loading → error), `test_state.py` (freshness states) |
| Measured properties | PAL-002/003 (WCAG contrast on rendered lines), LOG-005 (100 MB timing) |
| Regression from evidence | UI-005 (evidence 1: truncated rows) |

Coverage gate: 90 % of lines and branches (`uv run pytest --cov`).

## Next (v1.1 candidates)

1. Run `tools/probe.sh` against the sandbox. Replace the fake shapes with scrubbed fixtures.
2. Builds per project, if P9 confirms that `pipeline` accepts several IDs.
3. Live logs, as a separate opt-in. This needs ADR 0003 revisited first.
4. A contract check (CON-001) that compares sandbox responses with the fixtures.
