# ADR 0004 — V2: writes behind read + write mode

Status: accepted · 2026-12-02 · amends ADR 0002 · amended by ADR 0005 (variables view only; no writes to pipelines with secrets)

## Context

V2 is for DevOps work: changing pipeline and project variables, git and event triggers,
and the inline workflow YAML. Production pipelines must stay safe from accidental changes.

## Decision

1. **Read-only by default.** `:read-write` (`rw`) enables writes for the session only,
   after a confirmation. While writes are enabled:
   - the header shows `[RW]`;
   - a red banner reads `READ + WRITE ENABLED · every change asks for confirmation ·
     :read-only (ro) to go back`.
2. **Every write asks first.** A dialog shows the request (method and path) and a summary:
   `+ C = 3`, `~ A: 1 → 10`, `- B`, a trigger change, or a unified YAML diff. Only `y`
   applies the change.
3. **The write list is a code constant**, used only while the session is in read + write
   mode:
   - `PUT /api/pipelines/{name}` (no query parameters);
   - `PATCH /api/projects/{oid}`;
   - `DELETE /api/hermes/triggers/{event}/{oid}`.

   Run, restart, terminate, approve, deny, and deleting a pipeline or project match no
   rule, in any mode. `decrypt*` parameters stay refused.
4. **Secrets are never read.** Encrypted values show as `*****` and can only be replaced
   or deleted.
5. **Masked round trip gate.**
   - A PUT or PATCH resends every variable, so existing secrets go back as `*****`.
   - Writes to a resource that has encrypted variables are refused until
     `tools/probe-write.sh` has confirmed, in the sandbox project `z_old_1`, that Codefresh
     keeps the stored secret.
   - The user records that result as `[write] masked_values_verified = true` in
     `config.toml`.
6. **Writes are never retried.** A 409 asks the user to reload. Other errors are shown with
   their reason.
7. **Workflow editing** uses `$VISUAL` / `$EDITOR`, the same approach as k9s.
   - The temporary file has mode 0600 and is deleted when the editor closes.
   - A rename (`metadata.name`, `id`, `project`) is refused.
   - Workflows stored in git are read-only in cftui.

## Consequences

- The guarantee of ADR 0002 still holds in read-only mode, and the scenarios test it in
  both modes (`write_mode.feature`).
- Only `CodefreshClient._write` sends non-GET requests. A unit test enforces this.
- The content of git-stored workflows is not shown until an endpoint for it is confirmed.
