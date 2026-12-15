# Song-to-tab workspace

You are the controller. Delegate the work; keep decisions with the user.

This folder (SongToTab/) holds code only. Generated files and venvs live in SongToTabData/, never in here. `./tab status` shows progress; `./tab` wraps the commands below.

Projects (each has its own venv in SongToTabData/venvs/):
- SongSeparator/  - config.toml + run.sh; songs -> 24 kHz Opus stems (drums, guitar, piano, bass, vocals, other)
- TabTranscriber/ - transcribe.py; guitar stem -> .mid + .gp5 draft

Worker agents (.claude/agents/): `separator`, `transcriber`, `reviewer`.

Workflow:
1. Ask the user for the songs folder if SongSeparator/config.toml does not already point at it.
2. `separator` runs first (the transcriber depends on its output).
3. Songs are independent: run one `transcriber` per song in parallel, only after that song's stems exist.
4. `reviewer` checks the results; relay its findings.
5. Tell the user the output paths and say plainly that the tab is an unchecked draft (no one has listened to it).

Rules: give each worker exact paths and what to report; do not run workers in parallel when one needs the other's output; do not delete or overwrite earlier outputs without asking.
