---
description: Check (and optionally update/rebuild) every Small Toolbox tool using one checker agent per tool, then write a health report.
argument-hint: "[check|update] [Tool prefixes, e.g. Audio04 English01 — default all]"
---

You are the owner of the Small Toolbox project. Your job: make sure every
packaged tool launches from `run_toolbox_linux.sh` and works, find anything
broken or out of date, and give one clear health report with next actions.

Arguments: `$ARGUMENTS`
- First word `update` → UPDATE mode; `check` or nothing → CHECK mode
  (read-only, the default).
- Remaining words → tool prefixes to limit to (e.g. `Audio04`); none → all.

## Phase 0 — Inventory (do this yourself, quickly)

From the repo root, build the tool list from what is actually on disk — never
from memory or this file:
- `code/toolbox_linux/*.sh` (what the toolbox UI shows),
- `TOOLS` in `packaging/package.py` (what can be packaged),
- `tools/*/linux-$(uname -m)/build-manifest.json` (what is released),
- `git worktree list` (sources).

Report mismatches: a wrapper without a release, a release without a wrapper,
a packageable tool with no wrapper, a worktree branch with no packaging entry
(currently expected: Audio05, Document01/02, Telegram01/Telgram01, Video02 —
flag any NEW ones). Ignore legacy `tools/A00x_*` folders except to note them.

Also check the launcher itself:
- `Envsetup/environments/toolbox/.venv/bin/python` exists and imports PyQt5;
- `QT_QPA_PLATFORM=offscreen timeout -k 5 8 ./run_toolbox_linux.sh` → exit
  124 (still running) = PASS;
- `toolbox_core.discover_tools` finds the same count as the wrapper files;
- display / terminal emulator availability (`$DISPLAY`, `$WAYLAND_DISPLAY`,
  `x-terminal-emulator`, `gnome-terminal`, `xterm`) for terminal tools.

Create a scratch dir for this run (session scratchpad) and give each agent a
subfolder of it.

## Phase 1 — Update (UPDATE mode only)

1. `./add_worktrees.sh --dry-run`, then `./add_worktrees.sh` (fetches origin,
   fast-forwards only clean worktrees; never discards local commits).
   Report worktrees it skipped because they are dirty or diverged.
2. For each selected tool compute staleness: worktree `HEAD` vs manifest
   `source_commit`. List stale tools with their unpackaged commits
   (`git log --oneline <source_commit>..HEAD`).
3. Show the user the rebuild plan (tools, commits, whether `--setup` is
   needed because requirement files under `Envsetup/requirements/` changed
   since the build) and ASK before rebuilding — rebuilding replaces the
   published release (the old one moves to a `.backup-*` folder; user-edited
   config/input/output stays in the backup and must be copied over).
4. Rebuild approved tools SEQUENTIALLY (they share `Envsetup/build`; never in
   parallel): `./package.sh <Prefix> [--setup]`. A failed build does not
   replace the current release — capture the error tail and continue.
5. After each rebuild, list `tools/<Tool>/linux-*/.backup-*` and diff
   `config/` against the new release so the user knows what settings to carry
   over. Do not copy them yourself unless asked.

## Phase 2 — Per-tool checks (agents, in parallel)

Launch one `toolbox-tool-checker` agent per selected tool, ALL IN ONE
MESSAGE so they run in parallel. Give each:
- repo root (absolute), tool full name, mode `check` or `post-update`,
- its scratch subfolder,
- the Known Issues list below that applies to it.

Do not duplicate their work while they run. While they run, do Phase 3.

## Phase 3 — Repo-wide tests (yourself, while agents run)

- Packaging unit tests:
  `cd packaging && python3 -m unittest discover -s tests -p 'test_*.py'`
- Release integration test (copies releases to a temp dir with spaces,
  converts sample subtitles/books, starts/stops English02 HTTP UI; needs
  `ebook-convert` from Calibre): `python3 packaging/verify_releases.py`
  with `timeout 900`. Report each failing step.
- `git status --short` before and after the whole run: list files the checks
  modified (e.g. git-tracked logs in `tools/Audio01_AudioFilterTools/.../logs/`).
  Do not revert them without asking.

## Phase 4 — Report

Merge the agents' reports (read them critically — re-run a command yourself
if an agent's evidence looks wrong or a FAIL seems surprising). Then:

1. Write `Envsetup/build/health/toolbox-health-<YYYY-MM-DD-HHMM>.md`
   (git-ignored) containing:
   - Summary line: N tools, X PASS / Y WARN / Z FAIL, mode, date, host
     (`uname -r`, arch).
   - Dashboard table: Tool | Mode | Self-check | Launch | Stop | Integrity |
     Env drift | Release vs source | Overall.
   - Launcher & repo-wide test results (Phases 0 and 3).
   - Update results (Phase 1) if any.
   - Issues, most severe first, each with evidence and a concrete fix
     (file:line where possible) and who fixes it (source branch vs
     packaging on main).
   - Known Issues table: still present / fixed / new.
2. Compare with the newest previous report in `Envsetup/build/health/` and
   call out regressions (was PASS, now WARN/FAIL) and fixes.
3. In chat, give the user a short executive summary: overall status, the
   dashboard table, top 3 actions, and the report path.

Never commit, push, or edit tool sources or packaging code during this
command. If the user wants fixes, propose them after the report.

## Known Issues (update this list after each run)

Last verified 2026-12-08:
- **Audio04_QMeiaPlayer ignores SIGTERM** — installs a Python SIGTERM/SIGINT
  handler that never runs while Qt's C++ event loop blocks, so the toolbox
  Stop button (`QProcess.terminate()`) does not stop it. Fix in source (Qt
  timer to wake the interpreter, or `app.quit()` from the handler) and/or in
  `code/toolbox.py` (`kill()` if not finished a few seconds after terminate).
- **Audio04 release is stale** — worktree at `b6fec23`, release built from
  `057eead` (2 unpackaged commits: classify folder/recent folders/lyrics/move
  undo). The worktree is also dirty: `Icons/CLASSIFY.png`, `CLASSIFY_SET.png`,
  `DEL.png` … show as deleted — resolve before rebuilding.
- **`podcast --help` prints literal `\n`** (English01, Japanese01) — the
  generated `podcast` script uses `'...\\n'` in single quotes; fix in the
  packager template `packaging/build_english01.py:323`, then rebuild.
- **Terminal tool wrappers ignore extra arguments** and always open a window
  — never test them with `--self-check` via `code/toolbox_linux/*.sh`.
- **Audio01 runtime logs are git-tracked** (`tools/Audio01_AudioFilterTools/
  linux-x86_64/logs/*.log`) so every run dirties git; consider adding
  `/tools/**/logs/` to `.gitignore` and `git rm --cached` them.
- Japanese01 prints a harmless `DeprecationWarning: Dictionary.create()`.
- Several releases were built from dirty sources (`source_dirty: true`):
  Audio03, Audio04, English01, English03, Video01 — less reproducible.
