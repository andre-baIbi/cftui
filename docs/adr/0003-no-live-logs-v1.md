# ADR 0003 — No live log streaming in v1

Status: accepted · 2026-12-02

## Context

For running builds, Codefresh serves live logs through two transports:
- Firebase, with a token passed as `?auth=`.
- A websocket, with the API key passed as `?authorization=`.

Neither transport is publicly documented. Both put credentials in URLs. Finished builds
expose a temporary log URL to a JSON document.

## Decision

v1 does not stream logs. For a running build:
- The steps view polls `/workflow/{id}/context-revision` every 5 s.
- The log view says that the log becomes available when the build finishes.
- When the build reaches a final status, the log view loads the finished log.

## Consequences

- Pain point #3 (logs) is addressed for finished builds only.
- No credential travels in a URL. The endpoints `/user/firebaseAuth` and `/ws` are not
  in the allow-list.
- To revisit this decision: run probe P14 in the sandbox, then write a design that keeps
  tokens out of URLs, logs and crash reports.
