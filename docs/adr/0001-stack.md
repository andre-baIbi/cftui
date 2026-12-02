# ADR 0001 — Python + Textual

Status: accepted · 2026-12-02

## Context

The research compared Python/Textual, Go/Bubble Tea and Rust/ratatui. API latency
dominates at the expected scale (about 400 pipelines and a few thousand builds). The
biggest local risk is a 100 MB build log.

## Decision

The stack is Python 3.12+, Textual 8, httpx (async) and rapidfuzz, managed with uv. Logs
are shown by a custom virtualized `ScrollView` that renders only the visible lines.

## Consequences

- Headless UI tests with `App.run_test()` and Pilot.
- Measured on the 100 MB fixture: JSON parse 0.2 s and assembly 0.6 s. The full scenario
  (download from the double, parse, render, `G`, search) passes in under 4 s
  (`pytest -m perf`).
- Install with `uv tool install`. Delivery is not a single binary.
- Revisit this choice only if the perf scenario fails on real data.
