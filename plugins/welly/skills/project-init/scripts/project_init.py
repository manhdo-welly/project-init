#!/usr/bin/env python3
"""project_init.py: set up AGENTS.md + superpowers + agent-skills + graphify for a project.

Commands: detect | preflight | install | generate | wire | check | blindspots | init
Run with -h for options. Standard library only (Python 3.8+).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

BLOCK_VERSION = 1
BEGIN = "<!-- project-init:begin v%d -->" % BLOCK_VERSION
END = "<!-- project-init:end -->"
BEGIN_RE = re.compile(r"<!-- project-init:begin v(\d+) -->")
BLOCK_RE = re.compile(r"<!-- project-init:begin v\d+ -->.*?<!-- project-init:end -->", re.S)
TODO = "TODO(project-init)"
TEMPLATES = Path(__file__).resolve().parent.parent / "templates"

PLUGINS = [
    {"key": "superpowers", "plugin": "superpowers",
     "marketplace": "superpowers-marketplace", "repo": "obra/superpowers-marketplace"},
    {"key": "agent-skills", "plugin": "agent-skills",
     "marketplace": "addy-agent-skills", "repo": "addyosmani/agent-skills"},
]
GITIGNORE_LINES = [
    "graphify-out/cache/",
    "graphify-out/graph.html",
    "graphify-out/cost.json",
    "graphify-out/.graphify_python",
    "graphify-out/.graphify_chunk_*.json",
    "graphify-out/.needs_update",
]
IGNORE_DIRS = {
    ".git", "node_modules", "Library", "Temp", "Obj", "obj", "Logs", "UserSettings", "Builds",
    "build", "dist", ".venv", "venv", "__pycache__", "target", "Pods", ".gradle", ".dart_tool",
    ".next", "graphify-out", ".godot", "Binaries", "Intermediate", "Saved", "DerivedDataCache",
}
PRIORITY = ["unity", "godot", "unreal", "flutter", "android", "ios", "web", "rust", "go",
            "python", "dotnet", "jvm"]
LABELS = {
    "unity": "Unity", "godot": "Godot", "unreal": "Unreal Engine", "flutter": "Flutter",
    "android": "Android (Gradle)", "ios": "iOS/Swift", "web": "Web (Node)", "rust": "Rust",
    "go": "Go", "python": "Python", "dotnet": ".NET", "jvm": "JVM (Maven/Gradle)",
}


# ---------------------------------------------------------------- helpers
def claude_dir() -> Path:
    env = os.environ.get("PROJECT_INIT_CLAUDE_DIR") or os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(env) if env else Path.home() / ".claude"


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp-project-init")
    with open(str(tmp), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(str(tmp), str(path))


def run(cmd, cwd=None, timeout=180, env=None):
    try:
        p = subprocess.run(cmd, cwd=str(cwd) if cwd else None, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=timeout, universal_newlines=True, env=env)
        return p.returncode, (p.stdout or "").strip()
    except FileNotFoundError:
        return 127, "command not found: %s" % cmd[0]
    except subprocess.TimeoutExpired:
        return 124, "timed out after %ss" % timeout


def tail(text: str, n: int = 6) -> str:
    return "\n".join(text.splitlines()[-n:])


def is_git(root: Path) -> bool:
    return (root / ".git").exists()


def backup(root: Path, path: Path, stamp: str) -> None:
    if not path.exists() or path.is_symlink():
        return
    base = (root / ".git" / "project-init-backup") if is_git(root) else (root / ".project-init-backup")
    dest = base / stamp / path.relative_to(root)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(str(path), str(dest))


def walk(root: Path, maxdepth: int):
    """Yield (dir, depth) for root and subdirs up to maxdepth, skipping noise dirs."""
    stack = [(root, 0)]
    while stack:
        d, depth = stack.pop()
        yield d, depth
        if depth >= maxdepth:
            continue
        try:
            for c in sorted(d.iterdir()):
                if c.is_dir() and c.name not in IGNORE_DIRS and not c.name.startswith("."):
                    stack.append((c, depth + 1))
        except OSError:
            pass


# ---------------------------------------------------------------- detect
def detect_node(d: Path) -> dict:
    pkg = read_json(d / "package.json") or {}
    scripts = pkg.get("scripts", {}) if isinstance(pkg, dict) else {}
    locks = {"pnpm": "pnpm-lock.yaml", "yarn": "yarn.lock", "npm": "package-lock.json",
             "bun": "bun.lock"}
    found = [k for k, f in locks.items() if (d / f).exists()] or (["bun"] if (d / "bun.lockb").exists() else [])
    pm = found[0] if found else "npm"
    deps = {}
    for k in ("dependencies", "devDependencies"):
        deps.update(pkg.get(k, {}) if isinstance(pkg, dict) else {})
    fw = next((n for n in ("next", "nuxt", "react", "vue", "svelte", "@angular/core", "vite") if n in deps), "")
    return {"pm": pm, "scripts": scripts, "framework": fw, "typescript": "typescript" in deps or (d / "tsconfig.json").exists(),
            "multiple_lockfiles": len(found) > 1, "yarn_berry": (d / ".yarnrc.yml").exists()}


def detect_python(d: Path) -> dict:
    py = read_text(d / "pyproject.toml")
    pm = "uv" if (d / "uv.lock").exists() else "poetry" if (d / "poetry.lock").exists() else "pip"
    return {"pm": pm, "pytest": "pytest" in py or "pytest" in read_text(d / "requirements.txt"),
            "ruff": "ruff" in py}


def detect_unity(d: Path) -> dict:
    ver = ""
    for line in read_text(d / "ProjectSettings" / "ProjectVersion.txt").splitlines():
        if line.startswith("m_EditorVersion:"):
            ver = line.split(":", 1)[1].strip()
    has_tests = False
    meta_missing = 0
    scanned = 0
    for base in (d / "Assets", d / "Packages"):
        if not base.exists():
            continue
        for p in base.rglob("*"):
            scanned += 1
            if scanned > 200000:
                break
            n = p.name
            if p.suffix == ".asmdef" and ("UnityEngine.TestRunner" in read_text(p) or "testAssemblies" in read_text(p)):
                has_tests = True
            if base.name == "Assets" and not n.endswith(".meta") and not n.startswith(".") \
                    and not n.endswith("~") and not (p.parent / (n + ".meta")).exists():
                if not any(part.endswith("~") or part.startswith(".") for part in p.relative_to(base).parts):
                    meta_missing += 1
    ser = ""
    for line in read_text(d / "ProjectSettings" / "EditorSettings.asset").splitlines():
        if "m_SerializationMode:" in line:
            ser = line.split(":", 1)[1].strip()
    return {"version": ver, "has_tests": has_tests, "meta_missing": meta_missing,
            "serialization_mode": ser, "has_manifest": (d / "Packages" / "manifest.json").exists()}


def detect_stacks(root: Path) -> list:
    out = []
    unity_roots = []
    for d, depth in walk(root, 2):
        # Inside a Unity project, embedded UPM packages carry package.json: not separate stacks.
        if any(u in d.parents and d.relative_to(u).parts[0] in ("Assets", "Packages") for u in unity_roots):
            continue
        rel = "." if d == root else str(d.relative_to(root)).replace("\\", "/")
        names = {c.name for c in d.iterdir()} if d.exists() else set()
        has = lambda *f: any(x in names for x in f)  # noqa: E731
        unity = (d / "ProjectSettings" / "ProjectVersion.txt").exists()
        if unity:
            unity_roots.append(d)
            out.append({"id": "unity", "path": rel, "info": detect_unity(d)})
        if has("project.godot"):
            out.append({"id": "godot", "path": rel, "info": {}})
        if any(n.endswith(".uproject") for n in names):
            out.append({"id": "unreal", "path": rel, "info": {}})
        pub = read_text(d / "pubspec.yaml")
        if pub and "flutter" in pub:
            out.append({"id": "flutter", "path": rel, "info": {}})
        elif has("settings.gradle", "settings.gradle.kts") and (
                (d / "app" / "src" / "main" / "AndroidManifest.xml").exists()
                or "com.android" in read_text(d / "build.gradle") + read_text(d / "build.gradle.kts")):
            out.append({"id": "android", "path": rel, "info": {}})
        elif has("pom.xml", "build.gradle", "build.gradle.kts"):
            out.append({"id": "jvm", "path": rel, "info": {}})
        if any(n.endswith((".xcodeproj", ".xcworkspace")) for n in names) or has("Package.swift"):
            out.append({"id": "ios", "path": rel, "info": {"spm": has("Package.swift")}})
        if has("package.json"):
            out.append({"id": "web", "path": rel, "info": detect_node(d)})
        if has("Cargo.toml"):
            out.append({"id": "rust", "path": rel, "info": {}})
        if has("go.mod"):
            out.append({"id": "go", "path": rel, "info": {}})
        if has("pyproject.toml", "requirements.txt", "setup.py"):
            out.append({"id": "python", "path": rel, "info": detect_python(d)})
        if not unity and (any(n.endswith((".sln", ".csproj")) for n in names)):
            out.append({"id": "dotnet", "path": rel, "info": {}})
    out.sort(key=lambda s: (s["path"] != ".", PRIORITY.index(s["id"]), s["path"]))
    return out


def commit_style(root: Path) -> str:
    if not is_git(root):
        return "free-form"
    rc, out = run(["git", "log", "-20", "--format=%s"], cwd=root, timeout=20)
    if rc != 0:
        return "free-form"
    pat = re.compile(r"^(feat|fix|docs|build|chore|refactor|test|perf|ci|style|revert)(\(.+\))?!?:")
    return "Conventional Commits" if sum(1 for l in out.splitlines() if pat.match(l)) >= 10 else "free-form"


def detect(root: Path) -> dict:
    stacks = detect_stacks(root)
    return {"name": root.name, "root": str(root), "git": is_git(root), "stacks": stacks,
            "primary": stacks[0]["id"] if stacks else "generic", "commit_style": commit_style(root)}


# ---------------------------------------------------------------- stack content
def pm_cmds(info: dict) -> dict:
    pm = info["pm"]
    s = info["scripts"]
    run_ = {"npm": "npm run", "pnpm": "pnpm run", "yarn": "yarn", "bun": "bun run"}[pm]
    install = {"npm": "npm ci", "pnpm": "pnpm install --frozen-lockfile",
               "yarn": "yarn install --immutable" if info["yarn_berry"] else "yarn install --frozen-lockfile",
               "bun": "bun install --frozen-lockfile"}[pm]
    lines = [install]
    for name in ("dev", "test", "lint", "typecheck", "build"):
        if name in s:
            cmd = "%s %s" % (run_, name)
            if name == "test" and re.search(r"\bvitest\b", s[name]) and " run" not in s[name]:
                cmd += " -- --run   # plain 'test' starts watch mode; use --run for one-shot"
            lines.append(cmd)
    return {"lines": lines, "missing": [n for n in ("test", "lint", "build") if n not in s]}


def stack_commands(st: dict, root: Path) -> tuple:
    """Return (shell lines, notes[]) for one stack."""
    sid, info = st["id"], st["info"]
    notes = []
    if sid == "unity":
        v = info.get("version") or "<version>"
        lines = [
            "# Set UNITY_PATH to the Unity %s editor executable. Defaults:" % v,
            "#   macOS:   /Applications/Unity/Hub/Editor/%s/Unity.app/Contents/MacOS/Unity" % v,
            "#   Windows: C:\\Program Files\\Unity\\Hub\\Editor\\%s\\Editor\\Unity.exe" % v,
            "#   Linux:   ~/Unity/Hub/Editor/%s/Editor/Unity" % v,
            'UNITY="${UNITY_PATH:?set UNITY_PATH}"',
            "# EditMode tests (close the Editor on this project first; batch mode cannot share it)",
            '"$UNITY" -batchmode -nographics -projectPath . -runTests -testPlatform EditMode -testResults results-editmode.xml -logFile -',
            "# PlayMode tests (needs graphics: no -nographics)",
            '"$UNITY" -batchmode -projectPath . -runTests -testPlatform PlayMode -testResults results-playmode.xml -logFile -',
        ]
        notes.append("A non-zero exit code means failures or a run error; always read the results XML too.")
        notes.append("Only one Unity process can open a project. If you cannot run the Editor, say 'not verified in Unity' instead of claiming success.")
        if not info.get("has_tests"):
            notes.append("No test assemblies were detected when this section was generated. Create EditMode/PlayMode test assemblies (asmdef) before relying on TDD.")
    elif sid == "web":
        pc = pm_cmds(info)
        lines = pc["lines"]
        notes.append("Package manager: %s. Do not use another one (it creates a second lockfile)." % info["pm"])
        if pc["missing"]:
            notes.append("No package.json script for: %s. Add them, or document the real commands in Project overview." % ", ".join(pc["missing"]))
    elif sid == "python":
        pm = info["pm"]
        if pm == "uv":
            lines = ["uv sync", "uv run pytest"] + (["uv run ruff check ."] if info["ruff"] else [])
        elif pm == "poetry":
            lines = ["poetry install", "poetry run pytest"] + (["poetry run ruff check ."] if info["ruff"] else [])
        else:
            lines = ["pip install -r requirements.txt   # or: pip install -e .", "pytest"] + (["ruff check ."] if info["ruff"] else [])
        if not info["pytest"]:
            notes.append("pytest was not detected; document the real test runner in Project overview.")
    elif sid == "rust":
        lines = ["cargo build", "cargo test", "cargo clippy -- -D warnings", "cargo fmt --check"]
    elif sid == "go":
        lines = ["go build ./...", "go test ./...", "go vet ./..."]
    elif sid == "dotnet":
        lines = ["dotnet build", "dotnet test"]
    elif sid == "flutter":
        lines = ["flutter pub get", "flutter analyze", "flutter test", "flutter build apk --debug"]
    elif sid == "android":
        lines = ["./gradlew assembleDebug", "./gradlew test", "./gradlew lint"]
    elif sid == "ios":
        lines = (["swift build", "swift test"] if info.get("spm")
                 else ["xcodebuild -list", "# xcodebuild test -scheme <Scheme> -destination 'platform=iOS Simulator,name=<Device>'"])
        if not info.get("spm"):
            notes.append("xcodebuild needs a scheme and simulator destination: replace the placeholders above.")
    elif sid == "godot":
        lines = ["godot --headless --path . --import"]
        notes.append("No test or export command detected (GUT / gdUnit4): document them in Project overview.")
    elif sid == "jvm":
        lines = ["# Maven: mvn -q verify    Gradle: ./gradlew build"]
        notes.append("The two commands above are alternatives; use the build tool this project actually uses.")
    else:  # unreal / generic
        lines = []
        notes.append("No commands detected: document the exact build, test and lint commands in Project overview.")
    if st["path"] != ".":
        lines = ["(cd %s && %s)" % (st["path"], l) if l and not l.startswith("#") else l for l in lines]
    return lines, notes


BOUNDARIES = {
    "all": [
        "Never edit generated, vendored or build-output directories, and never edit lockfiles by hand.",
        "Never read aloud, print or commit secrets (`.env*`, keystores, `*.pem`, service-account JSON). Use committed `*.example` files with placeholder values.",
        "No destructive git commands (`reset --hard`, `push --force`, `clean -fd`) without explicit approval.",
        "Do not add dependencies without asking; state the reason, size and alternatives.",
    ],
    "unity": [
        "Never edit `Library/`, `Temp/`, `Logs/`, `UserSettings/`, `Builds/` or generated `*.csproj`/`*.sln`/`*.slnx`.",
        "Do not hand-edit Unity YAML (`*.unity`, `*.prefab`, `*.asset`, `*.mat`, `ProjectSettings/*`) unless no editor-script alternative exists; keep such diffs small and reviewed.",
        "Every asset or folder under `Assets/` is committed together with its `.meta`. Never delete or regenerate a `.meta` casually (it breaks GUID references).",
        "Renaming a class without renaming its file, or a serialized field without `[FormerlySerializedAs]`, silently breaks components. Check scenes and prefabs after such changes.",
        "Keep runtime code in assembly definitions; runtime assemblies must not reference `UnityEditor`.",
        "Do not change the Unity version, packages or render pipeline without approval.",
    ],
    "web": [
        "Anything exposed to the browser (`VITE_*`, `NEXT_PUBLIC_*`, bundled code) is public. Never put secrets there.",
        "Never use floating point for money; use integer minor units and format at the display edge.",
    ],
    "godot": ["Never edit `.godot/` or `*.import` files by hand."],
    "unreal": ["Never edit `Binaries/`, `Intermediate/`, `Saved/` or `DerivedDataCache/`. Binary `.uasset`/`.umap` files cannot be merged: coordinate before touching them."],
    "flutter": ["Never edit `build/`, `.dart_tool/` or generated `*.g.dart` / `*.freezed.dart` files; regenerate them."],
    "android": ["Never edit `build/` or `.gradle/`. Do not commit `local.properties`, keystores or `google-services.json` with real keys."],
    "ios": ["`project.pbxproj` is conflict-prone: make minimal, reviewed edits. Never edit `Pods/` or `DerivedData`. Do not commit signing certificates or provisioning profiles."],
}

WORKFLOW_ROWS = {
    "web": "| Frontend | `agent-skills:frontend-ui-engineering`, `browser-testing-with-devtools`, `performance-optimization` | Load the page for UI changes and check console errors; keyboard use, labels and focus states; watch bundle size |",
    "unity": "| Unity specifics | Skills named `unity:*` when available (UI, audio, localization, URP, optimization) | Follow Unity docs for the installed version; profile before optimizing; list touched assets and their `.meta` files in the PR |",
    "godot": "| Game feel | `agent-skills:performance-optimization` | Run the scene, profile before optimizing, describe manual checks in the PR |",
    "flutter": "| Mobile UI | `agent-skills:frontend-ui-engineering`, `performance-optimization` | Run on a device or emulator and describe manual checks in the PR |",
    "android": "| Mobile UI | `agent-skills:performance-optimization` | Run on a device or emulator and describe manual checks in the PR |",
    "ios": "| Mobile UI | `agent-skills:performance-optimization` | Run on a simulator or device and describe manual checks in the PR |",
}

GRAPH_NOTES = {
    "unity": "- Unity: graphify parses C# only. Scenes, prefabs, ScriptableObjects, Animator controllers, Inspector-wired UnityEvents, Addressables, `Resources.Load` and `SendMessage` references are invisible to it. Also search the YAML assets before concluding something is unused.",
    "godot": "- Godot: GDScript/scene (`.tscn`) wiring and signal connections made in the editor may be invisible to the graph. Also search scene files.",
    "web": "- Web: dynamic imports, string-keyed lookups and framework conventions (file-based routing) may be missing from the graph. Also search for the route or key string.",
}


def build_stack_section(det: dict, root: Path) -> str:
    stacks = det["stacks"]
    if not stacks:
        return "Stack not auto-detected. Document the exact build, test and lint commands in Project overview."
    parts = []
    for i, st in enumerate(stacks):
        lines, notes = stack_commands(st, root)
        label = LABELS[st["id"]]
        extra = " %s" % st["info"]["version"] if st["id"] == "unity" and st["info"].get("version") else ""
        head = "Primary stack: **%s%s**." % (label, extra) if i == 0 else "Also present: **%s** in `%s`." % (label, st["path"])
        body = head
        if lines:
            body += "\n\n```bash\n%s\n```" % "\n".join(lines)
        if notes:
            body += "\n\n" + "\n".join("- " + n for n in notes)
        parts.append(body)
    return "\n\n".join(parts)


def build_block(det: dict, root: Path) -> str:
    ids = [s["id"] for s in det["stacks"]]
    bounds = list(BOUNDARIES["all"])
    for sid in ids:
        bounds += BOUNDARIES.get(sid, [])
    rows = [WORKFLOW_ROWS[s] for s in dict.fromkeys(ids) if s in WORKFLOW_ROWS]
    notes = [GRAPH_NOTES[s] for s in dict.fromkeys(ids) if s in GRAPH_NOTES]
    done_extra = "- UI or gameplay changes: describe the manual check you performed, or state that you could not run it." \
        if set(ids) & {"unity", "godot", "web", "flutter", "android", "ios"} else ""
    text = (TEMPLATES / "agents-block.md").read_text(encoding="utf-8")
    for k, v in {
        "{{BEGIN}}": BEGIN, "{{END}}": END,
        "{{STACK_SECTION}}": build_stack_section(det, root),
        "{{STACK_WORKFLOW_ROWS}}": "\n".join(rows),
        "{{GRAPH_NOTES}}": "\n".join(notes),
        "{{BOUNDARIES}}": "\n".join("- " + b for b in bounds),
        "{{DONE_EXTRA}}": done_extra,
        "{{COMMIT_STYLE}}": det["commit_style"],
    }.items():
        text = text.replace(k, v)
    return re.sub(r"\n{3,}", "\n\n", text).rstrip("\n")


# ---------------------------------------------------------------- generate
GRAPHIFY_SECTION_RE = re.compile(r"^## graphify\b.*?(?=^## |\Z)", re.S | re.M)


def demote_headings(text: str, by: int = 2) -> str:
    out, fence = [], False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fence = not fence
        if not fence and re.match(r"^#{1,6} ", line):
            line = "#" * by + line
        out.append(line)
    return "\n".join(out)


def generate(root: Path, det: dict, dry_run: bool = False) -> dict:
    agents, claude = root / "AGENTS.md", root / "CLAUDE.md"
    res = {"actions": [], "errors": []}
    for p in (agents, claude):
        if p.is_symlink():
            res["errors"].append("%s is a symlink; replace it with a regular file first (CLAUDE.md must import AGENTS.md, not link to it)." % p.name)
    if res["errors"]:
        return res
    stamp = time.strftime("%Y%m%d-%H%M%S")
    block = build_block(det, root)
    existing = read_text(agents) if agents.exists() else ""
    if not existing:
        overview = (TEMPLATES / "overview.md").read_text(encoding="utf-8").replace("{{NAME}}", det["name"])
        new = overview + block + "\n"
        res["actions"].append("created AGENTS.md")
    elif BEGIN_RE.search(existing):
        new = BLOCK_RE.sub(lambda m: block, existing, count=1)
        res["actions"].append("refreshed managed block in AGENTS.md" if new != existing else "AGENTS.md already up to date")
    else:
        new = existing.rstrip("\n") + "\n\n" + block + "\n"
        res["actions"].append("appended managed block to existing AGENTS.md")
    # Fold hand-written CLAUDE.md content into AGENTS.md before replacing it.
    if claude.exists():
        body = GRAPHIFY_SECTION_RE.sub("", read_text(claude)).replace("@AGENTS.md", "").strip()
        if body and "Migrated from CLAUDE.md" not in new:
            new = new.rstrip("\n") + "\n\n## Migrated from CLAUDE.md\n" + demote_headings(body) + "\n"
            res["actions"].append("migrated existing CLAUDE.md content into AGENTS.md")
    if dry_run:
        res["actions"] = ["[dry-run] " + a for a in res["actions"]] + ["[dry-run] CLAUDE.md -> @AGENTS.md"]
        return res
    for p in (agents, claude):
        backup(root, p, stamp)
    if new != existing:
        atomic_write(agents, new)
    atomic_write(claude, "@AGENTS.md\n")
    res["actions"].append("CLAUDE.md now imports AGENTS.md")
    return res


# ---------------------------------------------------------------- preflight / install
def plugin_state(cdir: Path) -> dict:
    installed = (read_json(cdir / "plugins" / "installed_plugins.json") or {}).get("plugins", {})
    markets = read_json(cdir / "plugins" / "known_marketplaces.json") or {}
    enabled = (read_json(cdir / "settings.json") or {}).get("enabledPlugins", {})
    state = {}
    for p in PLUGINS:
        ids = [k for k in installed if k.split("@")[0] == p["plugin"]]
        if not ids:
            st = "missing"
        elif all(enabled.get(i) is False for i in ids):
            st = "disabled"
        else:
            st = "installed"
        known = any(m == p["marketplace"] or (v.get("source", {}) or {}).get("repo") == p["repo"]
                    for m, v in markets.items())
        state[p["key"]] = {"state": st, "ids": ids, "marketplace_known": known}
    return state


def graphify_state(cdir: Path) -> dict:
    return {"cli": shutil.which("graphify"), "skill": (cdir / "skills" / "graphify" / "SKILL.md").exists(),
            "uv": bool(shutil.which("uv")), "pipx": bool(shutil.which("pipx"))}


def preflight() -> dict:
    cdir = claude_dir()
    return {"claude_cli": shutil.which("claude"), "claude_dir": str(cdir),
            "plugins": plugin_state(cdir), "graphify": graphify_state(cdir),
            "python": sys.version.split()[0], "platform": sys.platform}


def install_plan(pf: dict, only=None) -> list:
    steps = []
    want = lambda k: not only or k in only  # noqa: E731
    for p in PLUGINS:
        if not want(p["key"]):
            continue
        st = pf["plugins"][p["key"]]
        if st["state"] == "installed":
            continue
        if not pf["claude_cli"]:
            steps.append({"id": p["key"], "cmd": None, "skip": "Claude Code CLI not found; plugins are Claude Code only. AGENTS.md fallbacks cover this."})
            continue
        if st["state"] == "disabled":
            steps.append({"id": p["key"], "cmd": ["claude", "plugin", "enable", st["ids"][0]]})
            continue
        if not st["marketplace_known"]:
            steps.append({"id": p["key"] + "-marketplace", "cmd": ["claude", "plugin", "marketplace", "add", p["repo"]]})
        steps.append({"id": p["key"], "cmd": ["claude", "plugin", "install", "%s@%s" % (p["plugin"], p["marketplace"])]})
    if want("graphify"):
        g = pf["graphify"]
        if not g["cli"]:
            if g["uv"]:
                cmd = ["uv", "tool", "install", "graphifyy"]
            elif g["pipx"]:
                cmd = ["pipx", "install", "graphifyy"]
            else:
                cmd = [sys.executable, "-m", "pip", "install", "--user", "graphifyy"]
            steps.append({"id": "graphify", "cmd": cmd})
            steps.append({"id": "graphify-skill", "cmd": ["graphify", "install"]})
        elif not g["skill"]:
            steps.append({"id": "graphify-skill", "cmd": ["graphify", "install"]})
    return steps


def do_install(steps: list, yes: bool, dry_run: bool) -> list:
    results = []
    for s in steps:
        r = {"id": s["id"], "cmd": " ".join(s["cmd"]) if s.get("cmd") else None}
        if s.get("skip"):
            r.update(status="skipped", detail=s["skip"])
        elif dry_run or not yes:
            r.update(status="planned")
        else:
            # Child tools must read and write the same config dir this script inspects.
            env = dict(os.environ, CLAUDE_CONFIG_DIR=str(claude_dir()))
            rc, out = run(s["cmd"], timeout=600, env=env)
            r.update(status="ok" if rc == 0 else "failed", rc=rc, detail=tail(out))
            if rc != 0 and s["id"] == "graphify":
                results.append(r)
                break  # later graphify steps depend on this one
        results.append(r)
    return results


# ---------------------------------------------------------------- wire
def portable_cmd(cmd: str) -> str:
    m = re.match(r'^"?(?:/|[A-Za-z]:\\)[^\s"]*graphify(?:\.exe)?"?\s+(.*)$', cmd)
    if not m:
        return cmd
    return "command -v graphify >/dev/null 2>&1 && graphify %s || true" % m.group(1)


def make_portable(obj) -> bool:
    changed = False
    if isinstance(obj, dict):
        for k, v in list(obj.items()):
            if k == "command" and isinstance(v, str):
                nv = portable_cmd(v)
                if nv != v:
                    obj[k] = nv
                    changed = True
            else:
                changed |= make_portable(v)
    elif isinstance(obj, list):
        for v in obj:
            changed |= make_portable(v)
    return changed


def ensure_gitignore(root: Path, dry_run: bool) -> list:
    p = root / ".gitignore"
    cur = read_text(p)
    have = set(l.strip() for l in cur.splitlines())
    add = [l for l in GITIGNORE_LINES if l not in have]
    if add and not dry_run:
        sep = "" if (not cur or cur.endswith("\n")) else "\n"
        atomic_write(p, cur + sep + ("\n# graphify (local/regenerated)\n" if cur else "# graphify (local/regenerated)\n") + "\n".join(add) + "\n")
    return add


def wire(root: Path, dry_run: bool = False, build_graph: bool = True) -> dict:
    res = {"steps": [], "warnings": []}
    g = shutil.which("graphify")
    add = ensure_gitignore(root, dry_run)
    res["steps"].append({"id": "gitignore", "status": "dry-run" if dry_run else "ok", "detail": "added %d line(s)" % len(add)})
    if not g:
        res["warnings"].append("graphify is not installed: skipped hooks and graph build. Run `install --yes`, then `wire` again. AGENTS.md fallbacks keep agents working meanwhile.")
        return res
    if dry_run:
        res["steps"].append({"id": "graphify", "status": "dry-run", "detail": "would run: claude install, hook install, update"})
        return res
    claude_md = root / "CLAUDE.md"
    saved = read_text(claude_md) if claude_md.exists() else None
    rc, out = run(["graphify", "claude", "install"], cwd=root, timeout=120)
    res["steps"].append({"id": "graphify-claude-install", "status": "ok" if rc == 0 else "failed", "detail": tail(out, 3)})
    # graphify writes its own section into CLAUDE.md; CLAUDE.md must only import AGENTS.md.
    if saved is not None:
        atomic_write(claude_md, saved)
    elif claude_md.exists():
        atomic_write(claude_md, "@AGENTS.md\n")
    sj = root / ".claude" / "settings.json"
    data = read_json(sj)
    if data is not None and make_portable(data):
        atomic_write(sj, json.dumps(data, indent=2) + "\n")
        res["steps"].append({"id": "portable-hooks", "status": "ok", "detail": "replaced absolute graphify path in .claude/settings.json"})
    if is_git(root):
        rc, out = run(["graphify", "hook", "install"], cwd=root, timeout=60)
        res["steps"].append({"id": "git-hooks", "status": "ok" if rc == 0 else "failed", "detail": tail(out, 3)})
    else:
        res["warnings"].append("Not a git repository: git hooks and merge driver skipped. Run `graphify update .` manually or `graphify watch .`.")
    if build_graph:
        if (root / "graphify-out" / "graph.json").exists():
            res["steps"].append({"id": "graph", "status": "ok", "detail": "graph.json exists; run `graphify update .` to refresh"})
        else:
            rc, out = run(["graphify", "update", "."], cwd=root, timeout=900)
            ok = rc == 0 and (root / "graphify-out" / "graph.json").exists()
            res["steps"].append({"id": "graph", "status": "ok" if ok else "FAILED", "detail": tail(out, 4)})
            if not ok:
                res["warnings"].append("First graph build FAILED (see detail). Agents will fall back to normal search until `graphify update .` succeeds.")
    return res


# ---------------------------------------------------------------- blindspots
def blindspots(root: Path, det: dict) -> list:
    bs = []
    add = lambda sev, i, msg: bs.append({"severity": sev, "id": i, "message": msg})  # noqa: E731
    git = det["git"]
    tracked = []
    if git:
        rc, out = run(["git", "ls-files"], cwd=root, timeout=60)
        tracked = out.splitlines() if rc == 0 else []
    else:
        add("high", "no-git", "Not a git repository: no git hooks, no merge driver, no history for backups. Graph freshness depends on manual `graphify update .`.")
    stacks = det["stacks"]
    if not stacks:
        add("high", "no-stack", "No known project type detected: AGENTS.md has generic boundaries and no commands until you document them in Project overview.")
    if len(stacks) > 1:
        add("medium", "multi-stack", "Multiple stacks detected (%s). Commands are listed per stack; confirm which one CI uses." % ", ".join("%s@%s" % (s["id"], s["path"]) for s in stacks))
    for s in stacks:
        i = s["info"]
        if s["id"] == "unity":
            if i.get("meta_missing"):
                add("high", "unity-meta", "%d file(s)/folder(s) under Assets/ have no .meta. Opening the project in Unity will generate them; commit them, or teammates get different GUIDs and broken references." % i["meta_missing"])
            if not i.get("has_tests"):
                add("high", "unity-no-tests", "No Unity test assemblies: TDD and the Verify stage have nothing to run until EditMode/PlayMode test assemblies exist.")
            if not i.get("has_manifest"):
                add("medium", "unity-no-manifest", "No Packages/manifest.json: the project may not open or build as-is.")
            if i.get("serialization_mode") not in ("", "2"):
                add("high", "unity-serialization", "Asset serialization is not 'Force Text' (m_SerializationMode=%s): scenes/prefabs are unreadable in diffs and agents cannot review them." % i["serialization_mode"])
            attrs = read_text(root / ".gitattributes")
            if "lfs" not in attrs and "merge=unityyamlmerge" not in attrs.lower():
                add("medium", "unity-merge", "No Unity merge or LFS rules in .gitattributes (graphify only adds its own graph.json rule): scene/prefab merge conflicts and large binaries are unmanaged.")
            ed = ""
            if i.get("version"):
                v = i["version"]
                cands = ["/Applications/Unity/Hub/Editor/%s" % v, "C:\\Program Files\\Unity\\Hub\\Editor\\%s" % v,
                         str(Path.home() / "Unity" / "Hub" / "Editor" / v)]
                ed = next((c for c in cands if Path(c).exists()), "")
                if not ed and not os.environ.get("UNITY_PATH"):
                    add("medium", "unity-editor", "Unity %s editor not found at the default Hub path and UNITY_PATH is unset: batch-mode test commands cannot run on this machine." % v)
            add("medium", "unity-cmds-unverified", "Unity test/build commands in AGENTS.md come from templates and were not executed by project-init. Run them once and fix any flags.")
        if s["id"] == "web" and s["info"].get("multiple_lockfiles"):
            add("medium", "web-lockfiles", "More than one lockfile in %s: pick one package manager and delete the others." % s["path"])
        if s["id"] == "web" and "test" not in s["info"].get("scripts", {}):
            add("high", "web-no-test", "package.json in %s has no 'test' script: the Verify stage has nothing to run." % s["path"])
    # secrets
    secret_pat = re.compile(r"(^|/)(\.env(\..+)?|.*\.(keystore|jks|pem|p12|pfx)|google-services\.json|GoogleService-Info\.plist|serviceAccount.*\.json)$")
    exposed = [f for f in tracked if secret_pat.search(f) and not f.endswith((".example", ".sample", ".template"))]
    if exposed:
        add("high", "secrets-tracked", "Secret-looking files are tracked by git: %s. Rotate them if real and remove from history." % ", ".join(exposed[:5]))
    elif git:
        for p in root.glob(".env*"):
            rc, _ = run(["git", "check-ignore", "-q", p.name], cwd=root, timeout=10)
            if rc != 0 and not p.name.endswith((".example", ".sample", ".template")):
                add("high", "secrets-unignored", "%s exists and is not git-ignored." % p.name)
    # large binaries without LFS
    big = []
    for f in tracked[:50000]:
        try:
            if (root / f).stat().st_size > 5 * 1024 * 1024:
                big.append(f)
        except OSError:
            pass
    if big and "filter=lfs" not in read_text(root / ".gitattributes"):
        add("medium", "large-files", "%d tracked file(s) over 5 MB and no Git LFS rules (e.g. %s)." % (len(big), big[0]))
    # CI
    ci = [".github/workflows", ".gitlab-ci.yml", "Jenkinsfile", ".circleci", "azure-pipelines.yml", "bitrise.yml", ".buildkite"]
    if not any((root / c).exists() for c in ci):
        add("medium", "no-ci", "No CI configuration found: nothing verifies the commands in AGENTS.md outside agents' own runs.")
    if not any((root / n).exists() for n in ("README.md", "README", "readme.md")):
        add("low", "no-readme", "No README: agents and teammates lack a human-written project description.")
    if len(tracked) > 5000:
        add("low", "big-repo", "%d tracked files: the first graph build may be slow and noisy; consider scoping with a .graphifyignore." % len(tracked))
    add("medium", "graph-code-only", "The auto-built graph covers code only. Docs, images and PDFs need `/graphify . --update` in Claude Code before queries can see them.")
    add("low", "plugins-restart", "Newly installed plugins load only in a new agent session: restart Claude Code before expecting superpowers/agent-skills to be active.")
    add("low", "hooks-trust", "Project hooks in .claude/settings.json require each teammate to trust the project once; per-clone git hooks need `graphify hook install` (or `check --fix`).")
    return bs


# ---------------------------------------------------------------- check
def check(root: Path, fix: bool = False) -> dict:
    res = []
    add = lambda st, i, msg, hint="": res.append({"status": st, "id": i, "message": msg, "hint": hint})  # noqa: E731
    agents, claude = root / "AGENTS.md", root / "CLAUDE.md"
    a = read_text(agents) if agents.exists() else ""
    m = BEGIN_RE.search(a)
    if not agents.exists():
        add("FAIL", "agents-md", "AGENTS.md missing", "run: project_init.py init")
    elif not m:
        add("FAIL", "agents-md", "AGENTS.md has no project-init managed block", "run: project_init.py generate")
    elif int(m.group(1)) != BLOCK_VERSION:
        add("WARN", "agents-md", "managed block is v%s, current is v%d" % (m.group(1), BLOCK_VERSION), "run: project_init.py generate")
    else:
        add("PASS", "agents-md", "AGENTS.md has managed block v%d" % BLOCK_VERSION)
    if a.count(TODO):
        add("WARN", "todos", "%d unresolved %s item(s) in AGENTS.md" % (a.count(TODO), TODO), "fill them in from the repo")
    c = read_text(claude).strip() if claude.exists() else ""
    add("PASS" if c == "@AGENTS.md" else "FAIL", "claude-md",
        "CLAUDE.md imports AGENTS.md" if c == "@AGENTS.md" else "CLAUDE.md must contain only @AGENTS.md", "run: project_init.py generate")
    g = shutil.which("graphify")
    add("PASS" if g else "WARN", "graphify-cli", "graphify on PATH" if g else "graphify not installed (optional; fallbacks apply)", "run: project_init.py install --yes")
    gj = root / "graphify-out" / "graph.json"
    if not gj.exists():
        add("WARN", "graph", "no graphify-out/graph.json", "run: graphify update .")
    else:
        stale = 0
        if is_git(root):
            rc, out = run(["git", "ls-files"], cwd=root, timeout=60)
            code = (".cs", ".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs", ".java", ".kt", ".swift", ".dart", ".gd")
            for f in (out.splitlines() if rc == 0 else [])[:20000]:
                if f.endswith(code):
                    try:
                        if (root / f).stat().st_mtime > gj.stat().st_mtime + 1:
                            stale += 1
                    except OSError:
                        pass
        add("PASS" if not stale else "WARN", "graph", "graph.json present" if not stale else "graph older than %d code file(s)" % stale, "run: graphify update .")
    if is_git(root):
        hook = read_text(root / ".git" / "hooks" / "post-commit")
        add("PASS" if "graphify" in hook else "WARN", "git-hooks", "post-commit hook installed" if "graphify" in hook else "graphify git hook missing in this clone", "run: graphify hook install (or check --fix)")
        rc, out = run(["git", "config", "--get", "merge.graphify.driver"], cwd=root, timeout=10)
        add("PASS" if rc == 0 and out else "WARN", "merge-driver", "merge driver registered" if rc == 0 and out else "graph.json merge driver not registered in this clone", "run: graphify hook install (or check --fix)")
    sj = read_json(root / ".claude" / "settings.json")
    if sj is None or "graphify" not in json.dumps(sj):
        add("WARN", "claude-hooks", "no graphify hook in .claude/settings.json", "run: project_init.py wire")
    elif re.search(r'"command": "(/|[A-Za-z]:\\\\)[^"]*graphify', json.dumps(sj, indent=1)):
        add("FAIL", "claude-hooks", "settings.json hook uses an absolute graphify path (breaks on other machines)", "run: project_init.py wire")
    else:
        add("PASS", "claude-hooks", "graphify hooks present and portable")
    gi = set(l.strip() for l in read_text(root / ".gitignore").splitlines())
    missing = [l for l in GITIGNORE_LINES if l not in gi]
    add("PASS" if not missing else "WARN", "gitignore", "graphify ignore rules present" if not missing else "missing .gitignore lines: %s" % ", ".join(missing), "run: project_init.py wire")
    pf = preflight()
    for p in PLUGINS:
        st = pf["plugins"][p["key"]]["state"]
        add("PASS" if st == "installed" else "WARN", "plugin-" + p["key"], "%s: %s" % (p["key"], st), "run: project_init.py install --yes")
    if fix:
        fixable = {"git-hooks", "merge-driver", "claude-hooks", "gitignore", "graph"}
        if any(r["status"] != "PASS" and r["id"] in fixable for r in res):
            w = wire(root)
            return {"checks": res, "fixed": w, "ok": not any(r["status"] == "FAIL" for r in res)}
    return {"checks": res, "ok": not any(r["status"] == "FAIL" for r in res)}


# ---------------------------------------------------------------- output
def emit(obj, as_json: bool, text_fn=None):
    if as_json or text_fn is None:
        print(json.dumps(obj, indent=2, ensure_ascii=False))
    else:
        print(text_fn(obj))


def text_check(r):
    mark = {"PASS": "[ok]  ", "WARN": "[warn]", "FAIL": "[FAIL]"}
    lines = ["%s %s: %s%s" % (mark[c["status"]], c["id"], c["message"], ("  -> " + c["hint"]) if c["status"] != "PASS" and c["hint"] else "") for c in r["checks"]]
    if "fixed" in r:
        lines.append("--fix applied: " + "; ".join("%s=%s" % (s["id"], s["status"]) for s in r["fixed"]["steps"]))
    return "\n".join(lines)


def text_blind(bs):
    return "\n".join("[%s] %s: %s" % (b["severity"], b["id"], b["message"]) for b in bs) or "none"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="project_init.py", description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=["detect", "preflight", "install", "generate", "wire", "check", "blindspots", "init"])
    ap.add_argument("path", nargs="?", default=".", help="project folder (default: current directory)")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--yes", action="store_true", help="allow install commands to run (install/init)")
    ap.add_argument("--dry-run", action="store_true", help="show what would change, change nothing")
    ap.add_argument("--only", help="install only: comma list of superpowers,agent-skills,graphify")
    ap.add_argument("--fix", action="store_true", help="check only: repair per-clone wiring")
    ap.add_argument("--no-graph", action="store_true", help="wire/init: skip the first graph build")
    a = ap.parse_intermixed_args(argv)
    root = Path(a.path).expanduser().resolve()
    if a.command != "preflight" and not root.is_dir():
        print("error: %s is not a directory" % root, file=sys.stderr)
        return 2
    only = set(a.only.split(",")) if a.only else None

    if a.command == "detect":
        emit(detect(root), a.json)
    elif a.command == "preflight":
        emit(preflight(), a.json)
    elif a.command == "install":
        steps = install_plan(preflight(), only)
        res = do_install(steps, a.yes, a.dry_run)
        emit({"steps": res, "needs_confirmation": bool(steps) and not a.yes and not a.dry_run}, a.json)
        if any(s["status"] == "failed" for s in res):
            return 1
        if steps and not a.yes and not a.dry_run and any(s.get("cmd") for s in steps):
            return 3
    elif a.command == "generate":
        r = generate(root, detect(root), a.dry_run)
        emit(r, a.json)
        return 1 if r["errors"] else 0
    elif a.command == "wire":
        r = wire(root, a.dry_run, not a.no_graph)
        emit(r, a.json)
        return 1 if any(s["status"] in ("failed", "FAILED") for s in r["steps"]) else 0
    elif a.command == "check":
        r = check(root, a.fix)
        emit(r, a.json, text_check)
        return 0 if r["ok"] else 1
    elif a.command == "blindspots":
        emit(blindspots(root, detect(root)), a.json, text_blind)
    elif a.command == "init":
        det = detect(root)
        pf = preflight()
        plan = install_plan(pf, only)
        inst = do_install(plan, a.yes, a.dry_run)
        gen = generate(root, det, a.dry_run)
        if gen["errors"]:
            emit({"detect": det, "generate": gen}, True)
            return 1
        wr = wire(root, a.dry_run, not a.no_graph)
        text = read_text(root / "AGENTS.md")
        todos = [i + 1 for i, l in enumerate(text.splitlines()) if TODO in l] if text else []
        out = {"detect": det, "install": inst, "generate": gen, "wire": wr,
               "todos": [{"line": n, "text": text.splitlines()[n - 1].strip()} for n in todos],
               "blindspots": blindspots(root, det),
               "needs_install_confirmation": any(s["status"] == "planned" for s in inst) and not a.dry_run}
        emit(out, True)
        failed = [s for s in inst if s["status"] == "failed"] + [s for s in wr["steps"] if s["status"] in ("failed", "FAILED")]
        return 1 if failed else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
