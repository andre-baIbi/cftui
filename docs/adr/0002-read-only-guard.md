# ADR 0002 — Read-only guarantee in the HTTP transport

Status: accepted · 2026-12-02 · amended by ADR 0004 (V2 writes behind read + write mode)

## Context

- Codefresh has mutating GET endpoints: `/builds/rebuild/{id}`, and
  `/workflow/{id}/pending-approval/approve|deny`.
- Codefresh also has secret-revealing parameters: `decrypt` and `decryptVariables`.
- There is no documented read-only API key.

A rule of "GET only" is therefore not enough.

## Decision

1. `ReadOnlyTransport` is the only transport. `make_http_client` is the only factory that
   creates an httpx client, and a unit test enforces this.
2. Every request must match a rule in a **constant** allow-list. A rule is method + host +
   path template + allowed query parameters. Path IDs are typed: `{oid}` is 24 hex
   characters. Unknown parameters are refused, and `decrypt*` parameters are refused by name.
3. A signed log URL is allowed only after the API returned it in `/progress/{id}`. It is
   fetched without the API key.
4. Refused requests raise `ReadOnlyViolation` before any I/O. They are recorded as
   `blocked` in `:api-calls` and shown in the status line.
5. No code path calls POST, PUT, PATCH or DELETE. A unit test checks the source for this.
6. Redirects are not followed, and the environment's proxy settings are ignored.

## Consequences

- To add an endpoint, change `allowlist.py` and add a scenario. A code review then sees
  every change to the guarantee.
- A least-privilege key and an RBAC team with Read privileges remain recommended as a
  second layer. They are not a substitute for the allow-list.
