{{BEGIN}}
<!-- Managed by project-init. Edit outside these markers, or refresh with `project_init.py generate`. -->

## Stack and commands
{{STACK_SECTION}}

## Workflow
Each stage has a fallback, so this file works whether or not a teammate has the plugins. Never skip a stage because a skill is missing; use the fallback.

Ownership: superpowers skills own the process stages (design, plan, build, debug, verify). agent-skills owns the engineering checklists (review, ship, security, performance, CI). If only one plugin is installed it owns every stage it covers. Do not run two process skills for the same stage. graphify is the lookup tool inside every stage.

| Stage | With plugins | Without plugins (fallback) |
|---|---|---|
| Orient | `graphify query` / `explain` / `path`; else read `graphify-out/GRAPH_REPORT.md` | Glob, Grep, Read, starting from the entry points in Project overview |
| Design | `superpowers:brainstorming`; `agent-skills:spec` for a written spec | 5-10 lines: goal, acceptance criteria, edge cases, non-goals. Wait for approval if ambiguous |
| Plan | `superpowers:writing-plans`; `agent-skills:plan` | Numbered checklist; each item states how it is verified |
| Isolate | `superpowers:using-git-worktrees` | Feature branch; never work on the default branch |
| Build | `superpowers:test-driven-development`; `agent-skills:build` for multi-task plans | Failing test first, minimal code, rerun, repeat |
| Debug | `superpowers:systematic-debugging` | Reproduce, find the root cause, then fix; no guess-and-patch |
| Verify | `superpowers:verification-before-completion` | Run every command under Definition of done and report the real output |
| Review | `agent-skills:review`; `superpowers:requesting-code-review` | Self-review the diff: correctness, readability, architecture, security, performance |
| Ship | `agent-skills:ship`; `superpowers:finishing-a-development-branch` | Checklist: tests green, docs updated, no debug code, changelog |
{{STACK_WORKFLOW_ROWS}}

Specs and plans live in `docs/superpowers/specs/` and `docs/superpowers/plans/`; commit them.
Instruction priority: the user's direct request > this file > skills > default behavior.

## Code navigation (graphify)
`graphify-out/` holds a committed knowledge graph of the code.
- Before grepping or opening many files, query it: `graphify query "<question>"`, `graphify explain "<concept>"`, `graphify path "<A>" "<B>"`.
- The graph is a map, not truth. Confirm against the real files before editing.
- After changing code run `graphify update .` (AST only, no API cost). The post-commit hook does this on commit; run it by hand for uncommitted work.
- Coverage is code only. Docs, images and PDFs enter the graph only after `/graphify . --update` in Claude Code; until then read them directly.
- If the graph looks stale or tiny, say so and fall back to normal search. "No references found" is not proof of no usage.
- Do not hand-edit `graphify-out/`. On a `graph.json` merge conflict, take either side, then run `graphify update .`.
- If `graphify` is not installed: read `graphify-out/GRAPH_REPORT.md` for the architecture overview, then use normal search. Do not install tools silently; point the user to Onboarding below.
{{GRAPH_NOTES}}

## Boundaries
{{BOUNDARIES}}

## Definition of done
- Every command under Stack and commands that applies has run and passed. Report actual output, never assumed results.
- New or changed behavior has a test, or a stated reason why not.
- No unrelated refactors or formatting churn in the diff.
- `graphify update .` has run.
- Docs updated if behavior or commands changed.
{{DONE_EXTRA}}

## Git
- Commit style: {{COMMIT_STYLE}}.
- Small, focused commits. Never commit secrets, build output or machine-specific paths.
- Never force-push or rewrite shared history without explicit approval.

## Working with multiple agents
- This file is the single source of truth. Tool-specific files (`CLAUDE.md`, etc.) only import it.
- Parallel agents work in separate branches or worktrees, never on the same files.
- Hand off state through committed artifacts (specs, plans, notes under `docs/`), not chat history.

## Onboarding (once per machine, once per clone)
Plugin lines apply to Claude Code only; other agents can skip them and use the fallbacks above.
```bash
claude plugin marketplace add obra/superpowers-marketplace
claude plugin install superpowers@superpowers-marketplace
claude plugin marketplace add addyosmani/agent-skills
claude plugin install agent-skills@addy-agent-skills
uv tool install graphifyy      # or: pipx install graphifyy
graphify install               # registers the /graphify skill
graphify hook install          # per clone: git hooks and merge driver are not versioned by git
```
Restart the agent session after installing plugins. If the `welly` plugin is installed (see its marketplace README), `/welly:project-init check` verifies the whole setup.
{{END}}
