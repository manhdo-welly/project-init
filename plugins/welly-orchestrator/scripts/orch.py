#!/usr/bin/env python3
"""Mechanics for the welly-orchestrator skills. Python 3 stdlib only; every command prints JSON."""
import fnmatch
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

MERGEABLE_STATUSES = ("mergeable", "clean")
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
SKIP_DIRS = {"node_modules", ".git", ".claude", "Library", "Temp", "build", "dist", ".gradle"}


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
    """Files whose repo-relative path equals marker or ends with '/' + marker (any depth)."""
    last = marker.rsplit("/", 1)[-1]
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
            elif e.name == last:
                rel = e.relative_to(repo).as_posix()
                if rel == marker or rel.endswith("/" + marker):
                    hits.append(rel)
    return hits


def detect_stack(repo):
    """Find stack markers. One stack -> that stack; two or more -> 'mixed' (never guess)."""
    repo = Path(repo)
    found = {}
    for stack, profile, markers in DETECTORS:
        for marker in markers:
            hits = _find(repo, marker)
            if profile == "android-gradle":  # Unity ships Android plugin manifests under Assets/
                hits = [h for h in hits if "Assets" not in h.split("/")]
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


def memory_key(path):
    """Memory directory key: every character outside [A-Za-z0-9] becomes '-' (no collapsing)."""
    return re.sub(r"[^A-Za-z0-9]", "-", path)


SECRET_PATTERNS = [
    r"AIza[0-9A-Za-z_-]{35}",
    r"GOCSPX-[0-9A-Za-z_-]{10,}",
    r"ya29\.[0-9A-Za-z_-]{10,}",
    r"EAA[0-9A-Za-z]{30,}",
    r"AKIA[0-9A-Z]{16}",
    r"eyJ[0-9A-Za-z_-]{5,}\.eyJ[0-9A-Za-z_-]{5,}\.[0-9A-Za-z_-]{5,}",
    r"-----BEGIN [A-Z ]*PRIVATE KEY",
    r"\"private_key\"\s*:",
    r"glpat-[0-9A-Za-z_-]{20}",
    r"gh[pousr]_[0-9A-Za-z]{36}",
    r"github_pat_[0-9A-Za-z_]{20,}",
    r"xox[abprs]-[0-9A-Za-z-]{10,}",
    r"(?i)\bBearer\s+[0-9A-Za-z._~+/=-]{16,}",
    r"(?i)\b\w*(?:secret|token|api[_-]?key|password|passwd|encryption_key)\w*['\"]?\s*[:=]\s*"
    r"(?!<|\$\{|\{\{)['\"]?[^\s'\"<]{4,}",
]
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.([A-Za-z]{2,})")
NOT_EMAIL_TLDS = {"png", "jpg", "jpeg", "gif", "svg", "webp", "ico", "bmp", "css", "js", "ts",
                  "json", "md", "txt", "mp3", "mp4", "woff", "woff2"}
ALLOWED_EMAILS = {"noreply@anthropic.com"}
SCAN_SKIP_DIRS = {".git", "node_modules", "Library", "Temp"}
MAX_SCAN_BYTES = 5 * 1024 * 1024


def _has_real_email(line):
    for m in EMAIL_RE.finditer(line):
        addr = m.group(0).lower()
        if m.group(1).lower() in NOT_EMAIL_TLDS or addr.split("@")[0] == "git" or addr in ALLOWED_EMAILS:
            continue
        return True
    return False


def scan_secrets(root, extra_patterns=None):
    """Return [{file, line, kind}] for secret-like text and real emails. Never returns values."""
    root = Path(root)
    pats = []
    for p in SECRET_PATTERNS + list(extra_patterns or []):
        try:
            pats.append(re.compile(p))
        except re.error:
            pats.append(re.compile(re.escape(p)))
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SCAN_SKIP_DIRS)
        for name in sorted(filenames):
            fp = Path(dirpath) / name
            rel = fp.relative_to(root).as_posix()
            try:
                if fp.stat().st_size > MAX_SCAN_BYTES:
                    found.append({"file": rel, "line": 0, "kind": "unscanned"})
                    continue
                data = fp.read_bytes()
            except OSError:
                found.append({"file": rel, "line": 0, "kind": "unscanned"})
                continue
            if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
                text = data.decode("utf-16", errors="replace")
            elif bytes([0]) in data[:8192]:
                continue  # binary (images, archives): not text, nothing to read
            else:
                text = data.decode("utf-8", errors="replace")
            for n, line in enumerate(text.splitlines(), 1):
                if any(p.search(line) for p in pats):
                    found.append({"file": rel, "line": n, "kind": "secret"})
                if _has_real_email(line):
                    found.append({"file": rel, "line": n, "kind": "email"})
    return found


def _git(repo, *args, check=True):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8")
    if check and r.returncode != 0:
        raise ValueError("git " + " ".join(args[:2]) + " failed: " + r.stderr.strip())
    return r


def snapshot(repo, base):
    """Branch ahead/behind vs base, worktrees and dirty file NAMES only. Open MRs come from the CLI."""
    repo = Path(repo)
    base_sha = _git(repo, "rev-parse", base).stdout.strip()
    names = _git(repo, "for-each-ref", "--format=%(refname:short)", "refs/heads").stdout.split()
    remotes = set(_git(repo, "for-each-ref", "--format=%(refname:short)", "refs/remotes").stdout.split())
    branches = []
    for name in names:
        if name == base:
            continue
        behind, ahead = _git(repo, "rev-list", "--left-right", "--count", base + "..." + name).stdout.split()
        merged = _git(repo, "merge-base", "--is-ancestor", name, base, check=False).returncode == 0
        on_remote = any(r.endswith("/" + name) for r in remotes)
        branches.append({"name": name, "ahead": int(ahead), "behind": int(behind),
                         "onRemote": on_remote, "merged": merged})
    worktrees = []
    cur = {}
    for line in _git(repo, "worktree", "list", "--porcelain").stdout.splitlines() + [""]:
        if line.startswith("worktree "):
            cur = {"path": line[9:], "branch": None}
        elif line.startswith("branch "):
            cur["branch"] = line[7:].replace("refs/heads/", "", 1)
        elif line == "" and cur:
            st = _git(cur["path"], "status", "--porcelain", check=False).stdout.splitlines()
            cur["dirtyFiles"] = sorted(s[3:].strip().strip('"') for s in st if len(s) > 3)
            worktrees.append(cur)
            cur = {}
    return {"base": base_sha, "branches": branches, "worktrees": worktrees}


def _gate_path(sha):
    return Path(tempfile.gettempdir()) / ("orch-gate-" + sha[:12])


def _long(path):
    p = str(Path(path).resolve())
    return "\\\\?\\" + p if os.name == "nt" and not p.startswith("\\\\?\\") else p


def _clear_readonly_and_retry(func, path, _exc):
    """rmtree error hook: read-only files (common after installs) block deletion; make writable, retry."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def verify_worktree(path, sha):
    """Raise ValueError unless the worktree HEAD is exactly sha and the tree is clean."""
    head = _git(path, "rev-parse", "HEAD").stdout.strip()
    want = _git(path, "rev-parse", "--verify", sha + "^{commit}").stdout.strip()
    if head != want:
        raise ValueError("worktree HEAD " + head + " does not match " + want)
    if _git(path, "status", "--porcelain").stdout.strip():
        raise ValueError("worktree is not clean")


def gate_worktree(repo, sha, remove=False):
    """Create (or with remove=True delete) a detached worktree at exactly sha for the exit gate."""
    repo = Path(repo)
    full = _git(repo, "rev-parse", "--verify", sha + "^{commit}").stdout.strip()
    path = _gate_path(full)
    if remove:
        if path.exists():
            _git(repo, "worktree", "remove", "--force", str(path), check=False)
        if path.exists():
            shutil.rmtree(_long(path), onerror=_clear_readonly_and_retry)
        _git(repo, "worktree", "prune", check=False)
        if path.exists():
            raise ValueError("could not remove " + str(path))
        return {"path": str(path), "removed": True}
    if path.exists():
        raise ValueError("gate worktree already exists: " + str(path))
    _git(repo, "-c", "core.longpaths=true", "worktree", "add", "--detach", str(path), full)
    try:
        verify_worktree(path, full)
    except ValueError:
        gate_worktree(repo, full, remove=True)
        raise
    return {"path": str(path)}


def eligible_mr(mr, cfg, trusted=True):
    """An MR may be auto-merged only if every condition holds, including mergeAuthority == 'auto'.

    Accepts GitLab fields (source_branch, target_branch, draft, detailed_merge_status, sha) and
    GitHub fields (headRefName, baseRefName, isDraft, mergeStateStatus, headRefOid).
    trusted=False (config differs from the committed copy at the base) forces not-eligible.
    """
    reasons = []
    if not trusted:
        reasons.append("config is not the committed copy at the base branch (treated as report-only)")
    source = mr.get("source_branch") or mr.get("headRefName")
    target = mr.get("target_branch") or mr.get("baseRefName")
    draft = mr.get("draft") if "draft" in mr else mr.get("isDraft")
    status = mr.get("detailed_merge_status") or mr.get("mergeStateStatus")
    status = status.lower() if isinstance(status, str) else status
    sha = mr.get("sha") or mr.get("headRefOid")
    vcs = cfg.get("vcs") if isinstance(cfg.get("vcs"), dict) else {}
    pattern = vcs.get("branchPattern") or ""
    if not pattern or not fnmatch.fnmatchcase(str(source or ""), pattern):
        reasons.append("source branch does not match " + (pattern or "branchPattern"))
    if not vcs.get("baseBranch") or target != vcs.get("baseBranch"):
        reasons.append("target branch is not " + str(vcs.get("baseBranch")))
    if draft is not False:
        reasons.append("MR is a draft")
    if status not in MERGEABLE_STATUSES:
        reasons.append("merge status is " + str(status))
    if not sha:
        reasons.append("sha is missing")
    ma = cfg.get("mergeAuthority")
    if not isinstance(ma, str) or ma != "auto":
        reasons.append("mergeAuthority is not 'auto' (report-only)")
    return {"eligible": not reasons, "reasons": reasons}


def config_trusted(repo, cfg_path, base):
    """Trusted only if the config file equals the committed copy at base (edits are not honored)."""
    repo = Path(repo)
    top = Path(_git(repo, "rev-parse", "--show-toplevel").stdout.strip()).resolve()
    try:
        rel = Path(cfg_path).resolve().relative_to(top).as_posix()
        current = Path(cfg_path).read_bytes()
    except (ValueError, OSError):
        return {"trusted": False}
    r = subprocess.run(["git", "-C", str(top), "show", base + ":" + rel], capture_output=True)
    if r.returncode != 0:
        return {"trusted": False}
    return {"trusted": r.stdout.replace(b"\r\n", b"\n") == current.replace(b"\r\n", b"\n")}


def _opt(args, name, default=None):
    """Pop '--name value' from args; return (value, remaining args)."""
    if name in args:
        i = args.index(name)
        return args[i + 1], args[:i] + args[i + 2:]
    return default, args


def _git_cmd(cmd, args):
    repo, args = _opt(args, "--repo", ".")
    if cmd == "snapshot":
        base, args = _opt(args, "--base", "main")
        _out(snapshot(Path(repo), base))
        return 0
    if cmd == "gate-worktree":
        remove = "--remove" in args
        args = [a for a in args if a != "--remove"]
        if len(args) != 1:
            raise ValueError("usage: gate-worktree <sha> [--remove] [--repo DIR]")
        _out(gate_worktree(Path(repo), args[0], remove=remove))
        return 0
    if cmd == "eligible-mr":
        base, args = _opt(args, "--base", None)
        if len(args) != 2:
            raise ValueError("usage: eligible-mr <mr.json> <cfg.json> --base <origin/branch> [--repo DIR]")
        mr = json.loads(Path(args[0]).read_text(encoding="utf-8"))
        cfg = json.loads(Path(args[1]).read_text(encoding="utf-8"))
        # Fail closed: without --base the config cannot be checked against the committed copy.
        trusted = bool(base) and config_trusted(Path(repo), Path(args[1]), base)["trusted"]
        r = eligible_mr(mr, cfg, trusted=trusted)
        _out(r)
        return 0 if r["eligible"] else 1
    base, args = _opt(args, "--base", "main")
    if len(args) != 1:
        raise ValueError("usage: config-trusted <cfg> --base <branch> [--repo DIR]")
    r = config_trusted(Path(repo), Path(args[0]), base)
    _out(r)
    return 0 if r["trusted"] else 1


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
    if cmd == "memory-key" and len(args) == 1:
        _out({"key": memory_key(args[0])})
        return 0
    if cmd == "scan-secrets" and args:
        extra = []
        if "--extra" in args:
            i = args.index("--extra")
            extra = args[i + 1:]
            args = args[:i]
        if len(args) != 1:
            print("usage: orch.py scan-secrets <dir> [--extra PATTERN ...]", file=sys.stderr)
            return 2
        r = scan_secrets(Path(args[0]), extra)
        _out(r)
        return 1 if r else 0
    if cmd in ("snapshot", "gate-worktree", "eligible-mr", "config-trusted"):
        try:
            return _git_cmd(cmd, args)
        except (ValueError, OSError) as e:
            _out({"error": str(e)})
            return 1
    print("unknown command or arguments: " + cmd, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
