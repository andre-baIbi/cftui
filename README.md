# cftui — Codefresh Classic TUI

```text
               ████                                                              ████
           █████████                                                            █████████
         ██████████                                                              ██████████
       █████████                                                                    █████████
      ████████                                                                        █████████
    █████████    █████████                                                             █████████
   █████████      ██████████████                                    ████████████████    █████████
   ████████        ████████████████                            ███████████████████       ████████
  ████████          ███████████████████                   ███████████████████████        █████████
 █████████          ██████████████████████             █████████████████████████          █████████
 █████████          █████████  █████████████        ███████████████████████████            ████████
█████████            █████████   ██████████████     ██████████████████████████             █████████
█████████             █████████    ██████████████     ████████████████████████             █████████
█████████             ███████████   ███████████████    ██████████████████████              █████████
█████████             ████████████    ██████████████    ████████████████████               █████████
█████████              ███████████     ██████████████    ██████████████████                █████████
█████████              ████████████     ██████████████   ██████████████████                █████████
█████████               ████████████      ████████████    █████████████████                █████████
█████████               ████████████      █████████████    ███████████████                 █████████
█████████                ████████████      █████████████   ██████████████                  █████████
█████████                █████████████      ████████████   █████████████                   █████████
█████████                 █████████████      ███████████   ████████████                    █████████
█████████                  ██████████████     ██████████   ██████████                      █████████
█████████                   ██████████████    ██████████   █████████                       █████████
 █████████                    ███████████████  █████████   ██████                         █████████
 █████████                      ████████████████████████   ███                            █████████
  █████████                       █████████████████████                                  █████████
   █████████                          █████████████████                                 █████████
    ████████                              ██████████████                                ████████
     █████████                                     ████████                           █████████
      █████████                                      ██████████                      █████████
        █████████                                       ███████                    █████████
          ██████████                                                            ██████████
             ███████                                                            ███████
                 ██                                                              ██



                              ▄████▄   ██████▀  ████████  ██    ██  ██
                             ██▀       ██          ██     ██    ██  ██
                             ██        █████       ██     ██    ██  ██
                             ██▄       ██          ██     ██▄  ▄██  ██
                              ▀████▀   ██          ██      ▀████▀   ██
```

### Tired of Codefresh's slow UI? Now you can dive through your projects/pipelines/builds way quicker!

A k9s-style terminal UI for Codefresh Classic pipelines and builds. 

Since V2, can also change git triggers, delete event triggers and edit
the inline workflow YAML, after enabling read + write mode for the session. Variables can
be viewed, but not changed (see ADR 0005).

```
 cftui  ctx:<account>/<user>  [RO]  last success 10:15:07 -03   ?:help  ::cmd  /:filter
 ─ builds(api/deploy)[25] ─── updated 10:15:07 (3s)
 STATUS    PIPELINE     BRANCH    SHA      TRIGGER  QUEUE  RUN     AGE
 RUNNING   api/deploy   main      a1b2c3d  build    4s     2m10s   2m
 FAILED    api/deploy   feat/x    9f8e7d6  build    1s     45s     1h

 <projects> <api> <deploy>
```

- **Read-only by default.** Every request passes an allow-list in the HTTP transport.
  Anything else is refused before the network, including the mutating GET endpoints
  (`/builds/rebuild/{id}`, `.../pending-approval/approve|deny`).
- **Read + write on demand (V2).** `:rw` enables a short list of writes for the session.
  A red `READ + WRITE ENABLED` banner stays visible, and every change shows what will be
  sent and waits for `y`. Running, restarting, terminating, approving and deleting builds or
  pipelines are never possible.
- **Pipeline sections, as in Codefresh.** Opening a pipeline shows builds, workflow (YAML),
  triggers, variables and settings.
- **One table per screen**, colon commands, `/` fuzzy filter (names and tags), `esc` to go back.
- **Loading screen** on the first load of a view, instead of an empty table.
- **Freshness on every view.** Each view shows when its data was last loaded. A failed refresh
  keeps the old data and marks it `STALE` with the reason.
- **Full build logs.** One step-ordered log for a finished build, with search. Logs up to
  100 MB stay usable.

---

## Contents

- [Tutorial](#tutorial)
  - [1. Requirements](#1-requirements)
  - [2. Install](#2-install)
  - [3. Store the API key](#3-store-the-api-key)
  - [4. First run](#4-first-run)
  - [5. Getting around](#5-getting-around)
  - [6. Common tasks](#6-common-tasks)
  - [7. Change triggers and the workflow (V2)](#7-change-triggers-and-the-workflow-v2)
  - [8. Validate against your sandbox (recommended before daily use)](#8-validate-against-your-sandbox-recommended-before-daily-use)
- [Columns](#columns)
- [Colors](#colors)
  - [Custom colors](#custom-colors)
  - [Startup](#startup)
  - [Confirm the build fields](#confirm-the-build-fields)
- [Loading screen](#loading-screen)
- [Reading the freshness indicator](#reading-the-freshness-indicator)
- [Read-only by default, read + write on demand](#read-only-by-default-read--write-on-demand)
- [Files cftui writes](#files-cftui-writes)
- [Limitations](#limitations)
- [Troubleshooting](#troubleshooting)
- [Development](#development)
  - [Layout](#layout)
  - [Conventions](#conventions)

---

## Tutorial

### 1. Requirements

- WSL (Ubuntu) on Windows, or any Linux/macOS shell
- Python 3.12 or later
- [uv](https://docs.astral.sh/uv/). It also installs Python 3.12 for you if WSL has an
  older version. Install it with one of:
  - `curl -LsSf https://astral.sh/uv/install.sh | sh` (official installer)
  - `sudo apt install -y pipx && pipx ensurepath && pipx install uv` (if astral.sh is blocked)

  Then open a new shell and check with `uv --version`.

  Without uv (needs Python ≥ 3.12):
  ```bash
  python3 -m venv ~/.venvs/cftui
  ~/.venvs/cftui/bin/pip install /mnt/c/Users/abalbi/Projetos/codefresh-tui
  mkdir -p ~/.local/bin && ln -sf ~/.venvs/cftui/bin/cftui ~/.local/bin/cftui
  ```
- A Codefresh API key. The token file is created in step 3.

### 2. Install

Do this in WSL. The repository is at `C:\Users\abalbi\Projetos\codefresh-tui`, which WSL
sees as `/mnt/c/Users/abalbi/Projetos/codefresh-tui`.

```bash
cd /mnt/c/Users/abalbi/Projetos/codefresh-tui
uv tool install .          # installs the `cftui` command in ~/.local/bin
cftui --version
```

If `cftui` is not found, run `uv tool update-shell` and then open a new shell.

`uv tool install .` must run in the folder that contains `pyproject.toml`. If an archive
extracted into `codefresh-tui/codefresh-tui`, use the inner folder.

To update after pulling changes: `uv tool install --reinstall .`

### 3. Store the API key

cftui reads the key **only** from a file. It never accepts the key as an argument.
The default location is `~/.config/cftui/token`, and the file must have mode `0600`.

To copy the existing key from Windows into WSL:

```bash
install -d -m 700 ~/.config/cftui
install -m 600 /mnt/c/Users/abalbi/cf_token.txt ~/.config/cftui/token
```

- Windows line endings (CRLF) and a UTF-8 BOM are removed automatically.
- Files on `/mnt/c` cannot have real Unix permissions. If you point cftui at a file there
  with `CFTUI_TOKEN_FILE=/mnt/c/...`, it starts but shows a warning. Prefer the copy in
  WSL, and delete the Windows copy when you no longer need it.
- To use another location: `export CFTUI_TOKEN_FILE=/path/to/token`.

**Recommended key setup (least privilege):**
- Ask an admin for a service account in a team that has only **Read** privileges on
  projects and pipelines.
- Create its key with the fewest scopes that work: `project`, `pipeline`, `build`,
  `workflow`. Run the sandbox probes (step 7) to confirm which scopes are needed.

The allow-list in cftui is the main guarantee. A read-only key is a second layer.

### 4. First run

```bash
cftui
```

cftui starts with a splash screen that shows only the logo above, for 3 seconds. The data
loads behind it. Press any key or click to close it early; that key does nothing else. In a
terminal smaller than 100 x 43 only the word "CFTUI" is shown, and below 41 x 5 there is no
splash. To turn it off, see [Startup](#startup).

The first screen is the project list. The header shows your account and user, the green
`[RO]` badge, and the time of the last successful refresh.

### 5. Getting around

**Commands.** Press `:`, type a command, then press `enter`. Each command has a full name
and an alias.

| Full name   | Alias | Arguments  | Opens                                                    |
|-------------|-------|------------|----------------------------------------------------------|
| `projects`  | `pj`  | `[filter]` | Project list                                             |
| `pipelines` | `pp`  | `[filter]` | Pipeline list (scoped to the current project)            |
| `builds`    | `b`   | `[status]` | Build list (scoped to the current pipeline)              |
| `steps`     | `st`  |            | Steps of the selected build                              |
| `logs`      | `l`   |            | Full log of the selected build                           |
| `api-calls` | `ac`  |            | Every request that was sent or blocked                   |
| `who-am-i`  | `me`  |            | Account, user and key scopes                             |
| `workflow`  | `wf`  |            | Pipeline YAML and where its steps live                   |
| `triggers`  | `tr`  |            | Git and event (cron) triggers of the pipeline            |
| `variables` | `var` |            | Variables of the pipeline, or of the selected project    |
| `settings`  | `set` |            | Pipeline configuration                                   |
| `read-write`| `rw`  |            | Enable changes for this session (asks first)             |
| `read-only` | `ro`  |            | Go back to read-only                                     |
| `filters`   | `fl`  |            | Saved filters                                            |
| `save-filter` | `sf` | `[text]`  | Save the current `/` filter (or `text`) as this screen's default |
| `clear-filter` | `cf` |          | Remove this screen's saved filter                        |
| `help`      | `h`   |            | Keys and commands                                        |
| `quit`      | `q`   |            | Exit                                                     |

Status arguments for `builds`: `running`, `pending`, `pending-approval`, `success`,
`failed`, `terminated`.

**Keys**

| Key           | Action                                                   |
|---------------|----------------------------------------------------------|
| `enter`       | Open the selected item (project → pipelines → pipeline sections → …) |
| `1` … `5`     | In a pipeline: builds, workflow, triggers, variables, settings |
| `v`           | Variables of the selected (or current) project           |
| `s`           | Variables: sort by name, or back to the original order   |
| `e`           | Edit the inline workflow in `$EDITOR` (read + write mode only) |
| `d`           | Delete a trigger (read + write mode only)                |
| `space`       | Enable or disable a git trigger (read + write mode only) |
| `esc`         | Clear the filter, or go back one level                   |
| `/`           | Fuzzy filter of the rows; in a log, search               |
| `l`           | Full log of the selected build                           |
| `r`           | Refresh now                                              |
| `n` / `N`     | Next / previous search match (log)                       |
| `g` / `G`     | Top / bottom (log)                                       |
| `?`           | Help                                                     |
| `ctrl+c`      | Quit                                                     |

Resource commands (`projects`, `pipelines`, `builds`) start a new breadcrumb, as in k9s.
Drill-down with `enter` adds a level to it, and `esc` removes one.

### 6. Common tasks

**Find the failed builds of a pipeline**

1. `:pp`, then press `enter`.
2. Type `/deploy` to filter the pipeline rows, then press `enter`.
3. Move to the pipeline and press `enter`. The builds of that pipeline open.
4. `:b failed`. The server filters by `status=error` and the pipeline ID.

**Read and search a log**

1. In the builds view, select a build and press `l`.
2. Press `/`, type `ERROR`, then press `enter`. The status line shows the number of matches.
3. Press `n` and `N` to move between matches, and `g` and `G` to go to the top or bottom.
4. For one step only: press `enter` on the build to open its steps, then press `enter` on
   a step.

**A build that is still running.** The steps view refreshes every 5 s. The log view shows
"full log available when the build finishes". When the build finishes, the log loads on
its own. There is no live streaming in v1 (see Limitations).

**Save a filter you always use**

1. Open the project and type `/deploy`. You can also skip this step and run
   `:save-filter deploy` directly in step 2.
2. Run `:sf`. The status line shows `saved filter 'deploy' for pipelines(<project>)`.
3. From now on, opening that project's pipelines applies the filter. The title shows
   `</deploy> [saved]`.
4. `esc` hides the filter for this visit only. To remove it for good, run `:cf` on that
   screen.
5. `:fl` lists every saved filter.

A saved filter belongs to one screen:
- the project list;
- the pipelines of one project, or the global `:pipelines` list;
- the builds of one pipeline, or the global `:builds` list.

Filters are stored in `~/.local/state/cftui/filters.json` (mode 0600). Saving or removing
a filter sends no request.

**Check what was sent.** `:ac` lists every request with time, method, path (IDs replaced
by `{oid}`, no query string), outcome, status and duration. A `blocked` row means the
allow-list refused a request. That indicates a bug, so please report it.

### 7. Change triggers and the workflow (V2)

1. Open a pipeline: `:pj`, then the project, then the pipeline. The section selector opens.
2. Run `:rw` and answer `y`. The header shows `[RW]` and a red banner reads
   `READ + WRITE ENABLED`.
3. Go to the section you want to change:
   - **Triggers** (`3`): `space` enables or disables a git trigger, and `d` deletes a
     trigger. Event triggers such as cron can only be deleted.
   - **Workflow** (`2`): `e` opens the YAML in `$VISUAL` / `$EDITOR` (default `vi`). Save
     and quit the editor to continue.
4. Every change opens a dialog with the request and a summary (for example
   `~ trigger on-push: enabled → disabled`, or a YAML diff). `y` applies it; `n` or `esc`
   cancels it.
5. `:ro` goes back to read-only.

**Variables are view only.** Pipeline variables are in section `4`. Project variables
open with `v` on a project row. Encrypted values show as `*****`, and cftui never reads
them. Press `s` to sort them by name (case ignored), and again for the original order.
To change a variable, use the Codefresh UI.

**Why variables are view only, and why some pipelines cannot be written at all:**
- The API has no way to change one variable. A change must resend the whole pipeline,
  and the existing secrets go back as `*****`.
- `tools/probe-write.sh` tested this in the sandbox project `z_old_1` on 2026-12-02.
  The result was `LOST`: Codefresh saved `*****` as the new value of the secret.
- Trigger and workflow changes also resend the pipeline. So cftui never writes a pipeline
  that has encrypted variables, in any mode. Event triggers (cron) are deleted through
  another endpoint and are not affected.

The probe stays available to check this again: `tools/probe-write.sh` (it only runs in
`z_old_1`). If a run stops halfway, `tools/probe-write.sh --cleanup` removes the leftover
`CFTUI_PROBE_SECRET`.

**Workflows stored in git** (`specTemplate`) show the repository, path and revision. The
steps live in that file, so edit them in git.

### 8. Validate against your sandbox (recommended before daily use)

`tools/probe.sh` runs only safe GET requests. It confirms the response shapes that cftui
expects. It reads the key into a temporary header file with mode `0600`, so the key never
appears in arguments or shell history.

```bash
tools/probe.sh                      # uses ~/.config/cftui/token
tools/probe.sh --pipeline-id <id>   # also checks the pipeline/status filters
```

Results go to `probes-out/` (mode 0700, ignored by git). The responses can contain
account data, so do not share them as they are. `tools/scrub.py probes-out tests/fixtures`
makes sanitized copies for test fixtures. Review them before you commit them.

---

## Columns

| View      | Columns                                                   |
|-----------|-----------------------------------------------------------|
| projects  | NAME, PIPELINES (`…` while pipelines load), TAGS          |
| pipelines | NAME (without the `<project>/` prefix), PROJECT, TAGS; BUILDS inside a project |
| builds    | STATUS, PIPELINE, BRANCH, SHA, COMMITTER, EXECUTOR, TRIGGER, QUEUE, RUN, DATE, AGE |
| steps     | NAME, STATUS, DURATION, ATTEMPT                           |

`-` means the value is empty or not returned by the API.

- **BUILDS** is the all-time build count of each pipeline. It appears only inside a project.
  - Each count is one request (`/api/workflow?pipeline=<id>&limit=1`, which reads `total`).
  - The counts load in the background, at most 4 requests at a time, and are cached for
    5 minutes.
  - `…` means the count is still loading. `?` means the request failed or the response had
    no `total`.
  - The global `:pipelines` view has no BUILDS column, to avoid one request per pipeline in
    the account.

- **COMMITTER** reads the first field present among `commitAuthor`, `committer` and
  `commitAuthorName`.
- **EXECUTOR** reads the first field present among `userName`, `initiator`, `triggeredBy`
  and `user`. The API has no response schema, so these field names come from the Codefresh
  UI and are not confirmed. See "Confirm the build fields" below.
- **DATE** is the creation time relative to today, in your time zone:

  | When              | DATE shows          |
  |-------------------|---------------------|
  | today             | `today 09:59`       |
  | yesterday         | `yesterday 23:59`   |
  | 2 to 6 days ago   | `Mon 18:30`         |
  | this year         | `Nov 25 23:59`      |
  | other years       | `2025-12-31 23:59`  |

The `/` filter matches the DATE text and the ISO date. `/today`, `/Nov 20`, `/2026-11-20`,
`/maria` and `/ci-bot` all work.

**Filter rule.** If any row contains the typed text, only those rows are shown. Otherwise
the filter falls back to fuzzy matching: `/apdep` finds `api/deploy`.

## Colors

The background is black and the text is white. The other colors come from the Codefresh
docs site stylesheet:

| Role                          | Color     |
|-------------------------------|-----------|
| background, even rows         | `#000000` |
| odd rows                      | `#0B0D17` |
| text (tables and logs)        | `#FFFFFF` |
| cursor row                    | `#11B5A4` |
| table header                  | `#3D7C84` |
| accent, success, `[RO]` badge | `#5FFFBF` |
| failed, errors                | `#F57F7F` |
| pending, warnings             | `#FFE484` |
| running                       | `#508EEB` |
| approval                      | `#646FD4` |
| terminated                    | `#F78132` |

### Custom colors

Copy [`docs/config.example.toml`](docs/config.example.toml) to `~/.config/cftui/config.toml`
and change only the keys you need. To use another file, set `CFTUI_CONFIG`.

```toml
[palette]
cursor  = "#FFB300"   # selected row
odd_row = "#1A2430"   # zebra stripe

[palette.status]
failed  = "#FF5252"
```

- Keys: `background, odd_row, surface, panel, primary, cursor, cursor_text, header,
  header_text, accent, foreground, muted, error, warning`.
- Statuses under `[palette.status]`: `running, pending, delayed, approval, success, failed,
  terminated, denied`.
- Colors are `#RRGGBB` or `#RGB`.
- Missing keys keep the defaults.
- An unknown key, an invalid color or invalid TOML is reported in the status line and
  ignored. cftui still starts.
- If text would be hard to read (contrast below 4.5:1), cftui applies the color but shows a
  warning.

The contrast between even and odd rows is 1.08:1, so the stripes are subtle. Text keeps a
contrast of at least 7:1 on both row colors, and at least 4.5:1 on the cursor row. Tests
measure these values and the black and white colors on the rendered screen
(`palette.feature`).

### Startup

The splash screen is on by default. To turn it off, add this to the same config file:

```toml
[startup]
splash = false
```

`splash` takes `true` or `false`. Any other value, or an unknown key in `[startup]`, is
reported in the status line and ignored, and the splash stays on.

### Confirm the build fields

`tools/probe.sh` prints the field names of one build (line `P7-workflow`), never their
values. The key stays out of argv.

If COMMITTER or EXECUTOR show `-` in cftui, send this list so the field names can be fixed.

## Loading screen

The first time a view loads, it shows `Loading <view>…` until the data arrives. If that
first load fails, the screen shows the reason, for example
`Could not load builds: 503 Service Unavailable · press r to retry`.

Later refreshes keep the data on screen, and the title shows `refreshing`.

## Reading the freshness indicator

| Title shows                                 | Meaning                                                    |
|---------------------------------------------|------------------------------------------------------------|
| `updated 10:15:07 (3s)`                     | Data loaded at 10:15:07, 3 seconds ago                     |
| `updated … · refreshing`                    | A refresh is running; the data on screen is still the old data |
| `STALE · updated 10:15:07 · 30s ago · 503…` | The last refresh failed (reason shown); the data is from 10:15:07 |
| `STALE · updated … · 91s ago`               | No successful refresh for more than 3 refresh intervals    |

The timestamp moves only after a successful refresh. The header shows `throttled` while
the client is backing off after HTTP 429.

Refresh intervals:

| View                    | Interval                                         |
|-------------------------|--------------------------------------------------|
| Builds                  | 5 s while a visible build is active, otherwise 30 s |
| Steps of a running build | 5 s                                             |
| Projects and pipelines  | 5 min (press `r` to refresh now)                 |

## Read-only by default, read + write on demand

Every request goes through `ReadOnlyTransport` (`src/cftui/api/transport.py`). It checks
the request against the constant allow-list in `src/cftui/api/allowlist.py`. These GETs
are always allowed:

| Method | Path                                    | Query parameters allowed                                    |
|--------|-----------------------------------------|-------------------------------------------------------------|
| GET    | `/api/user`                             | none                                                        |
| GET    | `/api/auth/key/{oid}`                   | none                                                        |
| GET    | `/api/projects`, `/api/projects/{oid}`  | `limit, offset, name`                                       |
| GET    | `/api/pipelines`                        | `limit, offset, projectId, id`                              |
| GET    | `/api/workflow`                         | `limit, page, status, pipeline, branchName, startDate, endDate, paginationReset, paginationDirection` |
| GET    | `/api/builds/{oid}`                     | none                                                        |
| GET    | `/api/workflow/{oid}/context-revision`  | none                                                        |
| GET    | `/api/progress/{oid}`                   | none                                                        |
| GET    | signed log URL returned by `/api/progress/{oid}` | as returned. Sent **without** the API key.         |
| GET    | `/api/pipelines/{name}` (V2)            | none, so `decryptVariables` is refused                      |
| GET    | `/api/hermes/triggers/pipeline/{oid}` (V2) | none                                                     |

Only after `:rw`, these writes are allowed too:

| Method | Path                                    | Used for                                                    |
|--------|-----------------------------------------|-------------------------------------------------------------|
| PUT    | `/api/pipelines/{name}`                 | git triggers, inline workflow (never for pipelines with encrypted variables) |
| DELETE | `/api/hermes/triggers/{event}/{oid}`    | event (cron) triggers                                       |

Writes are never retried: a failed write is reported, not repeated. A conflict (409) asks
you to reload. No rule allows running, restarting, terminating, approving or denying a
build, or deleting a pipeline or project.

The transport also enforces these rules:
- Only `https` to `g.codefresh.io`.
- `{oid}` must be a 24-character hex ID. This is why `/builds/rebuild/<id>` matches no rule.
- Any other parameter is refused. `decrypt` and `decryptVariables` are refused by name.
- Redirects are not followed.
- No proxy settings are taken from the environment.

The allow-list is not configurable, on purpose.

## Files cftui writes

| Path                                  | Content                                                   | Mode |
|---------------------------------------|-----------------------------------------------------------|------|
| `~/.local/state/cftui/debug.log`      | Request lines (method, templated path, status) with secrets redacted | 0600 |
| `~/.local/state/cftui/crash-*.txt`    | Redacted traceback, written only after a crash            | 0600 |
| `~/.local/state/cftui/filters.json`   | Saved filters (`:save-filter`)                            | 0600 |
| `$TMPDIR/cftui-*.yaml`                | The workflow while you edit it; deleted right after the editor closes | 0600 |

cftui does not save logs, screenshots or responses anywhere else.

## Limitations

- **Referenced YAML content is not shown.** For a workflow stored in git, cftui shows the
  repository, path, revision and context, but not the file content. The endpoint for that
  content is not documented.
- **Variables cannot be changed.** See section 7 and ADR 0005.
- **Pipelines with encrypted variables cannot be written.** This includes trigger and
  workflow changes. Event triggers can still be deleted.

- **No live log streaming.** Live logs use undocumented Firebase/websocket transports that
  put credentials in URLs. In v1, a running build shows its steps, and the full log appears
  when the build finishes.
- **No builds filtered by project.** The API has no project filter. A per-pipeline fan-out
  costs one request per pipeline. This waits for probe P9: if `pipeline=` accepts several
  IDs, the filter can be added.
- **Field names are inferred.** The official spec has no response schemas. Field names come
  from the official CLI and SDK and are parsed with fallbacks. Run `tools/probe.sh` and
  report any view that shows `?` or `-` where you expect data.
- **No committer column.** The API field name is not confirmed (probe P10).
- **No metrics dashboard.** Queue and run time are shown per build.

## Troubleshooting

| Symptom                                  | Fix                                                        |
|------------------------------------------|------------------------------------------------------------|
| `token file not found`                   | Do step 3, or set `CFTUI_TOKEN_FILE`                       |
| `token file must be mode 0600`           | `chmod 600 ~/.config/cftui/token`                          |
| Warning about a Windows filesystem       | Move the token into WSL (step 3)                           |
| `API key invalid or revoked`             | Create a new key and replace the token file                |
| `Forbidden: missing permission or key restricted by rate limiting` | Check the key scopes and team privileges, or wait: Codefresh may have restricted the key after unusual activity |
| Many `STALE` rows with `timeout`         | Network or Codefresh is slow. Check `:ac` for durations.   |

---

## Development

```bash
uv sync                      # create .venv with dev dependencies
uv run pytest                # BDD scenarios + unit tests (perf scenarios excluded)
uv run pytest -m perf        # 100 MB log scenario
uv run pytest --cov          # coverage report; fails under 90 %
uv run ruff check src tests && uv run ruff format --check src tests
uv run mypy                  # strict
```

### Layout

```
src/cftui/
  __main__.py          entry point (arguments refused, token from file)
  app.py               Textual app: views, navigation, prompt, refresh loop
  commands.py          colon-command registry (full name + alias)
  token.py             token file loading and validation
  redact.py            redaction, debug log, crash reports
  fuzzy.py             local fuzzy filter
  api/allowlist.py     the read-only allow-list (constant)
  api/transport.py     ReadOnlyTransport: guard → credentials → network → audit
  api/client.py        typed GET methods, retry/backoff
  api/models.py        tolerant parsing, status normalization, durations
  api/audit.py         in-memory request log for :api-calls
  store/               cache, freshness, build pager
  logs/                log assembly and terminal-safe sanitizing
  views/log_view.py    virtualized log viewer
tests/
  features/*.feature   Gherkin scenarios (tagged RO-*, KEY-*, FR-*, ERR-*, NAV-*, …)
  step_defs/           pytest-bdd step definitions
  fakes.py             in-memory Codefresh double (respx)
  unit/                pure logic and static read-only checks
tools/                 sandbox probes and fixture scrubber
docs/                  plan, ADRs, research pointer
```

### Conventions

- Everything in the repository is in English.
- Commits follow [Conventional Commits](https://www.conventionalcommits.org/), for example
  `feat(api): add read-only allow-list transport`.
- Every feature has at least one scenario in `tests/features/`, written before the code.
  The scenario must fail without the change.
- The tests use these techniques:
  - decision tables (field fallbacks)
  - boundary values (dates, stale and refresh thresholds)
  - equivalence classes (token files, HTTP status codes)
  - state transitions (loading → fresh → stale)
  - measured contrast ratios (colors)
  - a 100 MB performance case
- Never commit tokens, HAR files, raw probe output, or unscrubbed fixtures. `.gitignore`
  covers the usual names.
