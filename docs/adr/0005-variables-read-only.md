# ADR 0005 — Variables are view only; pipelines with secrets are never written

Status: accepted · 2026-12-02 · amends ADR 0004

## Context

- **The API.** The Classic API has no endpoint that changes one variable:
  - `PUT /pipelines/{name}` replaces the whole pipeline;
  - `PATCH /projects/{id}` takes the whole variable list.
- **The CLI.** The official CLI does the same, and reads secrets with `decryptVariables`
  to keep them.
- **The probe.** `tools/probe-write.sh` ran in the sandbox project `z_old_1` on
  2026-12-02. It resent a pipeline whose encrypted value came back as `*****`. Result:
  **LOST**. Codefresh saved `*****` as the new value of the secret.
- **The alternative.** The only way to keep the secrets is to read them in clear before
  every write. The user decided against it.

## Decision

1. Variables (pipeline and project) are **view only**. `a`, `e` and `d` in the variables
   view say that variables are read-only and send nothing.
2. `PATCH /api/projects/{oid}` is removed from the write allow-list.
3. **No PUT to a pipeline that has encrypted variables, in any mode.** This covers trigger
   toggles, git trigger deletion and workflow edits. Event (cron) trigger deletion uses
   `DELETE /hermes/triggers/...`, which does not resend variables, and stays allowed.
4. The `[write] masked_values_verified` setting is removed. A config file that still has a
   `[write]` section gets a warning.
5. `tools/probe-write.sh` stays, to check again if Codefresh changes this behaviour.

## Consequences

- No cftui action can overwrite a secret.
- Changing variables, or changing triggers or the workflow of pipelines with secrets,
  happens in the Codefresh UI.
