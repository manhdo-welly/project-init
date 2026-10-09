# project-init

One command to give a project a shared, committed `AGENTS.md` and wire it to **superpowers**, **agent-skills** and **graphify**. `CLAUDE.md` only imports `AGENTS.md`.

## Install (per teammate, once)
Install the `welly` plugin from the team marketplace (see the marketplace README). Requirements: Python 3.8+, git. Optional: the `claude` CLI and `uv`/`pipx` for installing plugins and graphify. On Windows use Git Bash.

## Use
In Claude Code, inside or pointing at a project: `/welly:project-init`. The skill detects the stack, asks once before installing anything missing, generates `AGENTS.md`, wires graphify, fills the project overview from the repo, and reports blind spots.

Without Claude Code, run the script directly:
```bash
python3 <plugin folder>/skills/project-init/scripts/project_init.py init <project>   # generate + wire, JSON report
python3 <plugin folder>/skills/project-init/scripts/project_init.py check <project>  # verify a clone
python3 <plugin folder>/skills/project-init/scripts/project_init.py check --fix <project>
```

## What it changes in a project
- `AGENTS.md`: your text stays; a block between `<!-- project-init:begin -->` and `<!-- project-init:end -->` is generated and refreshed on every run.
- `CLAUDE.md`: replaced by `@AGENTS.md` (old content is migrated into `AGENTS.md` first).
- `.claude/settings.json`: graphify hooks, written portable (no machine paths).
- `.gitignore`, `.gitattributes`, git hooks and merge driver for graphify; `graphify-out/` (graph committed, cache and html ignored).
- Backups of replaced files: `.git/project-init-backup/` (or `.project-init-backup/` outside git).

Nothing is installed without confirmation (`install --yes`).

## Teammate without the plugins
The generated `AGENTS.md` has a fallback for every workflow stage and an Onboarding section with the install commands, so it works either way.

## Develop
```bash
cd <plugin folder>/skills/project-init && python3 -m unittest discover -s tests -b
```
Change the generated text in `templates/` or the stack data in `scripts/project_init.py`, never in a project's managed block.

## Known limits
- Test and build commands per stack come from templates; project-init does not execute them.
- The auto-built graph covers code only; docs, images and PDFs need `/graphify . --update` in Claude Code.
- Stack detection scans two folder levels; deeper monorepo packages are not listed.
- Plugin install state is read from `~/.claude/plugins/`; other agents (Codex, Cursor) just use the fallbacks.
