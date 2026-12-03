# cftui

A k9s-style terminal UI for Codefresh Classic. Work in WSL
(`/mnt/c/Users/abalbi/Projetos/codefresh-tui`).

## Stack

- Python 3.12+, uv, Textual 8, httpx, rapidfuzz, PyYAML, platformdirs.
- Tests: pytest-bdd (features in `tests/features`, steps in `tests/step_defs`), respx, pytest-cov.
- Lint/types: ruff (line length 100), mypy --strict.

## Layout

- `src/cftui/app.py`: the Textual app (views, commands, read + write mode).
- `src/cftui/api/`: `client.py` (Codefresh API), `transport.py` + `allowlist.py` (the guard).
- `src/cftui/commands.py`, `filters.py`, `palette.py`, `views/`, `logs/`, `store/`.
- `docs/adr/0001–0005`: design decisions. Read them before you change a behavior.
- `docs/plan-v1.md`: scope and the map from scenario IDs to feature files.
- `tools/probe-write.sh`: write probe against the sandbox project.

## Safety rules (do not break these)

- Read only by default. Every HTTP call goes through `ReadOnlyTransport` and its allow-list
  (method + host + path template + query). Writes are allowed only by `WRITE_RULES`, only
  after `:rw`, and always with a confirmation.
- Never write to the real Codefresh account unless the user approves it in the chat. The only
  sandbox is the project `z_old_1` (any pipeline in it).
- Variables are view only (ADR 0005). A PUT overwrites encrypted values with `*****`, so
  cftui never writes a pipeline that has encrypted variables.
- Never print, log or commit the token. The token file is set by `CFTUI_TOKEN_FILE`.
- Never retry writes. A 409 is a conflict.

## Working rules

- All code, docs and commits are in English. Talk to the user in Brazilian Portuguese,
  short and objective.
- Every feature or fix needs BDD scenarios first, with an ID (for example `PAL-008`), tested
  with real test techniques (equivalence classes, boundaries, measured properties). Add the
  row to `docs/plan-v1.md`.
- Conventional Commits (feat, fix, docs, test, refactor, chore). Bump the version in
  `src/cftui/__init__.py`, `pyproject.toml` and `USER_AGENT` in `api/transport.py`, then run
  `uv lock`.
- Before you commit, run:

  ```sh
  uv run ruff check . && uv run ruff format --check .
  uv run mypy --strict src
  uv run pytest -q --cov        # coverage gate is 90%
  uv run pytest -q -m perf
  ```

- Update `README.md` when a command, key or config option changes.
- Ask before you start if a requirement is not clear.
