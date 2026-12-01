# welly-orchestrator

Plugin that sets up and runs the orchestrator (Quản Đốc) for any Welly project (web, Android app, Unity game).

| Command | Purpose |
|---|---|
| `/welly-orchestrator:create-new` | First run: detect the stack and write `.welly/orchestrator.json`; then start the orchestrator |
| `/welly-orchestrator:save-works` | Save work state to carry to another machine |
| `/welly-orchestrator:restore-works` | Restore that state without overwriting existing memory |

The plugin runs alongside the project-local skills (`/start-orchestrator`, `/save-works`, `/restore-works`) of Welly Console and azip-master; it does not replace them.

Mechanics (stack detection, secret scan, gate worktree, eligible-MR check) live in `scripts/orch.py` (Python 3 stdlib) and are tested with pytest: `python -m pytest plugins/welly-orchestrator/tests`.

Status: 0.1.0, work in progress (sprint S391). The `unity-game` profile is unverified.
