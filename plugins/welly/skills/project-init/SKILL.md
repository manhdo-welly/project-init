---
name: project-init
description: Use when a project needs AGENTS.md or its AI-agent setup standardized, when onboarding a repo or teammate to superpowers, agent-skills and graphify, or when AGENTS.md is missing, stale, or CLAUDE.md duplicates it.
---

# project-init

## Overview
AGENTS.md is committed and shared, so it must work for any teammate whether or not they have the plugins. The script does the mechanics (detect stack, install, generate, wire graphify, check, blind spots); you do the judgment (fill TODOs, write the report).

`CLAUDE.md` is always exactly `@AGENTS.md`. AGENTS.md is always 100% English, whatever language the conversation uses.

## Procedure
Run `python3 "<this skill's folder>/scripts/project_init.py" <command> <project>`. Python 3.8+; on Windows use Git Bash.

1. **Target.** Given path, else current directory. For a project name, match an exact folder name among the session's folders; zero or several matches: ask. Never guess.
2. **Install.** Run `install`. Exit 3 lists missing pieces: show the exact commands, ask the user once, then run `install --yes`. Exit 0: nothing to do.
3. **Init.** Run `init`. It returns JSON (`detect`, `generate`, `wire`, `todos`, `blindspots`). A step with status `FAILED` or `failed` is a failure: report it.
4. **Fill TODOs.** Every `TODO(project-init)` is in Project overview, outside the managed block. Replace each with 1-3 facts read from the repo (README, entry points, build scripts, `docs/`); use `graphify query` for entry points when a graph exists. Facts you cannot confirm stay as TODO and go in the report.
5. **Verify.** Run `check`: no `FAIL`. `WARN` for optional plugins or the TODOs you left is acceptable.
6. **Report**, in the user's language, in your final message (not a file): files created or changed, what was installed, then **Blind spots**: the script's `blindspots` by severity plus what you noticed in the repo. Every finding you add yourself needs evidence: run the command that proves it and report only what its output shows. Say which AGENTS.md commands you ran and which you did not.

Teammate on a fresh clone: `check --fix`, then report what changed (it repairs per-clone git hooks and the merge driver).

## Rules
- No install without the step-2 confirmation: plugins install from GitHub marketplaces and run third-party code. The user's request to "install if missing" is not that confirmation, because they have not seen the commands. If the user cannot answer now, stop at exit 3 and report install as pending.
- Never edit inside `<!-- project-init:begin -->…<!-- project-init:end -->`; `generate` overwrites it. Change the template instead.
- Existing content is kept (appended or migrated); backups go to `.git/project-init-backup/`.
- New plugins load only in a new session: say so.

## Red flags: stop
| Thought | Reality |
|---|---|
| "Install names are probably right; mark them unverified" | `install` derives them from real marketplace data. Run it. |
| "The graphify hook message is noise here" | Follow it, or state why the graph is unusable. |
| "Put the full guide in CLAUDE.md too" | CLAUDE.md is `@AGENTS.md` only. |
| "AGENTS.md can follow the user's language" | English only. |
| "Fill the TODO with a plausible guess" | Leave it and report it. |
| "AGENTS.md covers it, skip the report" | The blind-spots report is a required deliverable. |
| "`planned` means it installed" | `planned` means nothing ran. |
| "They asked me to install, so that counts as consent" | Show the exact commands and ask. No answer means pending, not yes. |
| "I noticed a risk; report it as High" | Unverified is not High. Run the check, quote the output, or drop it. |
| "I added a file, so that risk is handled" | Read the file. `.gitattributes` from graphify only covers `graph.json`, not Unity merges or LFS. |

## Commands
| Command | Does |
|---|---|
| `detect`, `preflight`, `blindspots` | Read-only facts |
| `install [--yes] [--only a,b]` | Plan or run missing installs (exit 3 = needs confirmation) |
| `generate` | Create or refresh AGENTS.md and CLAUDE.md |
| `wire [--no-graph]` | graphify hooks, portable settings, .gitignore, first graph |
| `check [--fix]` | Verify the setup; `--fix` repairs wiring |
| `init` | generate + wire, plus TODOs and blind spots as JSON |

All accept `--dry-run` and `--json`.
