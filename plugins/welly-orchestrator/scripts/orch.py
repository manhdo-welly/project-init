#!/usr/bin/env python3
"""Mechanics for the welly-orchestrator skills. Python 3 stdlib only; every command prints JSON."""
import json
import sys
from pathlib import Path

STACKS = ("web", "app", "game", "mixed")
HOSTS = ("gitlab", "github")
CLIS = ("glab", "gh")
MERGE_AUTHORITIES = ("report-only", "auto")

# (stack, profile, marker files). A marker with "/" is a path from the repo root;
# a bare name matches anywhere in the tree.
DETECTORS = [
    ("web", "web-cloudflare", ["wrangler.jsonc", "wrangler.toml", "wrangler.json"]),
    ("app", "android-gradle", ["AndroidManifest.xml"]),
    ("game", "unity-game", ["ProjectSettings/ProjectVersion.txt"]),
]
SKIP_DIRS = {"node_modules", ".git", "Library", "Temp", "build", "dist", ".gradle"}


def _is_str_list(v):
    return isinstance(v, list) and all(isinstance(i, str) for i in v)


def validate_config(path):
    """Validate a .welly/orchestrator.json. mergeAuthority is 'report-only' unless exactly 'auto'."""
    errors = []
    try:
        cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return {"ok": False, "errors": [f"cannot read config: {e}"], "mergeAuthority": "report-only"}
    if not isinstance(cfg, dict):
        return {"ok": False, "errors": ["config must be a JSON object"], "mergeAuthority": "report-only"}

    version = cfg.get("version")
    if version != 1 or isinstance(version, bool):
        errors.append("version must be the integer 1")
    if cfg.get("stack") not in STACKS:
        errors.append("stack must be one of " + str(list(STACKS)))
    if not isinstance(cfg.get("profile"), str) or not cfg.get("profile"):
        errors.append("profile must be a non-empty string")
    if "language" in cfg and not isinstance(cfg["language"], str):
        errors.append("language must be a string")

    vcs = cfg.get("vcs")
    if not isinstance(vcs, dict):
        errors.append("vcs must be an object")
    else:
        if vcs.get("host") not in HOSTS:
            errors.append("vcs.host must be one of " + str(list(HOSTS)))
        if vcs.get("cli") not in CLIS:
            errors.append("vcs.cli must be one of " + str(list(CLIS)))
        for k in ("baseBranch", "branchPattern"):
            if not isinstance(vcs.get(k), str) or not vcs.get(k):
                errors.append("vcs." + k + " must be a non-empty string")
        if "protectedBranches" in vcs and not _is_str_list(vcs["protectedBranches"]):
            errors.append("vcs.protectedBranches must be a list of strings")

    gates = cfg.get("gates")
    if not isinstance(gates, list):
        errors.append("gates must be a list")
    else:
        for i, g in enumerate(gates):
            if not isinstance(g, dict) or not isinstance(g.get("name"), str) or not isinstance(g.get("cmd"), str):
                errors.append("gates[%d] needs string name and cmd" % i)
            else:
                for k in ("scope", "when"):
                    if k in g and not isinstance(g[k], str):
                        errors.append("gates[%d].%s must be a string" % (i, k))

    if "neverDo" in cfg and not _is_str_list(cfg["neverDo"]):
        errors.append("neverDo must be a list of strings")
    sec = cfg.get("secrets", {})
    if not isinstance(sec, dict) or any(
        k in sec and not _is_str_list(sec[k]) for k in ("extraPatterns", "forbiddenReadPaths")
    ):
        errors.append("secrets.extraPatterns and secrets.forbiddenReadPaths must be lists of strings")
    for k in ("docs", "release"):
        if k in cfg and not isinstance(cfg[k], dict):
            errors.append(k + " must be an object")
    if "externalSystems" in cfg and not isinstance(cfg["externalSystems"], list):
        errors.append("externalSystems must be a list")
    hb = cfg.get("heartbeat")
    if hb is not None and (
        not isinstance(hb, dict)
        or ("cron" in hb and not isinstance(hb["cron"], str))
        or ("enabled" in hb and not isinstance(hb["enabled"], bool))
    ):
        errors.append("heartbeat must be {cron: string, enabled: bool}")

    ma = cfg.get("mergeAuthority")
    if not isinstance(ma, str) or ma not in MERGE_AUTHORITIES:
        errors.append("mergeAuthority must be 'report-only' or 'auto' (treated as 'report-only')")
        ma = "report-only"
    return {"ok": not errors, "errors": errors, "mergeAuthority": ma}


def _find(repo, marker):
    if "/" in marker:
        return [marker] if (repo / marker).is_file() else []
    hits = []
    pending = [repo]
    while pending:
        d = pending.pop()
        try:
            entries = list(d.iterdir())
        except OSError:
            continue
        for e in entries:
            if e.is_dir():
                if e.name not in SKIP_DIRS:
                    pending.append(e)
            elif e.name == marker:
                hits.append(e.relative_to(repo).as_posix())
    return hits


def detect_stack(repo):
    """Find stack markers. One stack -> that stack; two or more -> 'mixed' (never guess)."""
    repo = Path(repo)
    found = {}
    for stack, profile, markers in DETECTORS:
        for marker in markers:
            hits = _find(repo, marker)
            if hits:
                found.setdefault((stack, profile), []).extend(hits)
    if not found:
        return {"stack": "unknown", "profiles": [], "evidence": []}
    evidence = {e for hits in found.values() for e in hits}
    if ("web", "web-cloudflare") in found and (repo / "pnpm-workspace.yaml").is_file():
        evidence.add("pnpm-workspace.yaml")
    keys = list(found)
    stack = keys[0][0] if len(keys) == 1 else "mixed"
    return {"stack": stack, "profiles": [p for _, p in keys], "evidence": sorted(evidence)}


def _out(obj):
    print(json.dumps(obj, ensure_ascii=False))


def main(argv):
    if not argv:
        print("usage: orch.py <command> ...", file=sys.stderr)
        return 2
    cmd, args = argv[0], argv[1:]
    if cmd == "validate-config" and len(args) == 1:
        r = validate_config(Path(args[0]))
        _out(r)
        return 0 if r["ok"] else 1
    if cmd == "detect" and len(args) == 1:
        _out(detect_stack(Path(args[0])))
        return 0
    print("unknown command or arguments: " + cmd, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
