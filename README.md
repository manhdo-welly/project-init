# welly-marketplace

Claude Code marketplace for Welly team plugins.

| Plugin | Skill | Command |
|---|---|---|
| `welly` 1.0.0 | `project-init`: shared `AGENTS.md` + superpowers, agent-skills and graphify setup for any project | `/welly:project-init` |

## Install (each teammate, once)
```bash
claude plugin marketplace add manhdo-welly/project-init     # or a local path to this folder
claude plugin install welly@welly-marketplace
```
Restart Claude Code, then run `/welly:project-init` inside a project.

## Offer it to the whole team from a project
Commit this to the project's `.claude/settings.json` so Claude Code proposes the marketplace and plugin to teammates who open the repo (replace the placeholder repo):
```json
{
  "extraKnownMarketplaces": {
    "welly-marketplace": { "source": { "source": "github", "repo": "manhdo-welly/project-init" } }
  },
  "enabledPlugins": { "welly@welly-marketplace": true }
}
```

## Release a new version
1. Change the plugin under `plugins/welly/`.
2. Run its tests: `cd plugins/welly/skills/project-init && python3 -m unittest discover -s tests -b`.
3. Bump `version` in `plugins/welly/.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json`.
4. Validate: `claude plugin validate . --strict` and `claude plugin validate plugins/welly --strict`.
5. Push. Teammates run `claude plugin marketplace update welly-marketplace`.

Never test installs against your real config: use a throwaway `CLAUDE_CONFIG_DIR`.
