"""Tests for project_init.py. Run: python3 -m unittest discover -s tests -v (from the skill folder)."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import project_init as pi  # noqa: E402

GRAPHIFY_STUB = """#!/bin/sh
echo "$@" >> "$STUB_LOG"
case "$1 $2" in
 "claude install")
   printf '## graphify\\n\\nstub rules\\n' >> CLAUDE.md
   mkdir -p .claude
   printf '{"hooks":{"PreToolUse":[{"matcher":"Bash|Grep","hooks":[{"type":"command","command":"/abs/bin/graphify hook-guard search"}]}]}}' > .claude/settings.json ;;
 "hook install")
   mkdir -p .git/hooks; echo graphify > .git/hooks/post-commit
   git config merge.graphify.driver "graphify merge-driver %O %A %B" ;;
 "update .")
   if [ -n "$STUB_FAIL_UPDATE" ]; then echo boom; exit 1; fi
   mkdir -p graphify-out; echo '{}' > graphify-out/graph.json ;;
esac
exit 0
"""
CLAUDE_STUB = """#!/bin/sh
echo "claude $@" >> "$STUB_LOG"
exit 0
"""


def sh(cmd, cwd):
    subprocess.run(cmd, cwd=str(cwd), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()
        self.proj = self.tmp / "proj"
        self.proj.mkdir()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.cdir = self.tmp / "claude"
        (self.cdir / "plugins").mkdir(parents=True)
        self.log = self.tmp / "stub.log"
        self.log.write_text("")
        self._env = dict(os.environ)
        os.environ["PROJECT_INIT_CLAUDE_DIR"] = str(self.cdir)
        os.environ["STUB_LOG"] = str(self.log)
        os.environ.pop("STUB_FAIL_UPDATE", None)
        # PATH with no graphify/claude/uv unless a test adds stubs.
        os.environ["PATH"] = "%s:/usr/bin:/bin" % self.bin

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env)
        self._tmp.cleanup()

    def stub(self, name, body):
        p = self.bin / name
        p.write_text(body)
        p.chmod(p.stat().st_mode | stat.S_IEXEC)

    def git_init(self):
        sh(["git", "init", "-q"], self.proj)
        sh(["git", "-c", "user.email=a@b", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "feat: init"], self.proj)

    def unity(self, meta=True):
        (self.proj / "ProjectSettings").mkdir()
        (self.proj / "ProjectSettings" / "ProjectVersion.txt").write_text("m_EditorVersion: 6000.0.30f1\n")
        d = self.proj / "Assets" / "_Game"
        d.mkdir(parents=True)
        (d / "Player.cs").write_text("class Player {}")
        if meta:
            (self.proj / "Assets" / "_Game.meta").write_text("")
            (d / "Player.cs.meta").write_text("")

    def web(self, pm="pnpm", scripts=None):
        scripts = {"test": "vitest", "build": "vite build"} if scripts is None else scripts
        (self.proj / "package.json").write_text(json.dumps({"name": "x", "scripts": scripts}))
        lock = {"pnpm": "pnpm-lock.yaml", "yarn": "yarn.lock", "npm": "package-lock.json"}[pm]
        (self.proj / lock).write_text("")

    def agents(self):
        return (self.proj / "AGENTS.md").read_text()


class TestDetect(Base):
    def test_unity(self):
        self.unity()
        d = pi.detect(self.proj)
        self.assertEqual(d["primary"], "unity")
        self.assertEqual(d["stacks"][0]["info"]["version"], "6000.0.30f1")

    def test_unity_embedded_upm_package_is_not_web(self):
        self.unity()
        pkg = self.proj / "Packages" / "com.x"
        pkg.mkdir(parents=True)
        (pkg / "package.json").write_text("{}")
        self.assertEqual([s["id"] for s in pi.detect(self.proj)["stacks"]], ["unity"])

    def test_web_pnpm_vitest_one_shot_note(self):
        self.web()
        st = pi.detect(self.proj)["stacks"][0]
        lines, _ = pi.stack_commands(st, self.proj)
        self.assertEqual(st["info"]["pm"], "pnpm")
        self.assertTrue(any("pnpm run test -- --run" in l for l in lines))

    def test_python_uv(self):
        (self.proj / "pyproject.toml").write_text("[tool.ruff]\n[tool.pytest]\n")
        (self.proj / "uv.lock").write_text("")
        st = pi.detect(self.proj)["stacks"][0]
        self.assertEqual((st["id"], st["info"]["pm"]), ("python", "uv"))
        self.assertIn("uv run pytest", pi.stack_commands(st, self.proj)[0])

    def test_monorepo_subproject(self):
        self.unity()
        sub = self.proj / "tools" / "site"
        sub.mkdir(parents=True)
        (sub / "package.json").write_text("{}")
        ids = [(s["id"], s["path"]) for s in pi.detect(self.proj)["stacks"]]
        self.assertEqual(ids, [("unity", "."), ("web", "tools/site")])

    def test_no_stack(self):
        d = pi.detect(self.proj)
        self.assertEqual(d["primary"], "generic")
        self.assertIn("not auto-detected", pi.build_block(d, self.proj))
        self.assertNotIn(pi.TODO, pi.build_block(d, self.proj))


class TestPortable(unittest.TestCase):
    def test_cases(self):
        self.assertEqual(pi.portable_cmd("/Users/me/bin/graphify hook-guard read"),
                         "command -v graphify >/dev/null 2>&1 && graphify hook-guard read || true")
        self.assertEqual(pi.portable_cmd('C:\\Tools\\graphify.exe hook-guard read'),
                         "command -v graphify >/dev/null 2>&1 && graphify hook-guard read || true")
        self.assertEqual(pi.portable_cmd("echo hi"), "echo hi")
        already = "command -v graphify >/dev/null 2>&1 && graphify x || true"
        self.assertEqual(pi.portable_cmd(already), already)


class TestGenerate(Base):
    def test_fresh_creates_both_files_english_and_idempotent(self):
        self.unity()
        d = pi.detect(self.proj)
        r = pi.generate(self.proj, d)
        self.assertEqual(r["errors"], [])
        text = self.agents()
        self.assertIn(pi.BEGIN, text)
        self.assertIn(pi.END, text)
        self.assertEqual((self.proj / "CLAUDE.md").read_text(), "@AGENTS.md\n")
        self.assertTrue(all(ord(c) < 128 for c in text), "AGENTS.md must be plain English/ASCII")
        pi.generate(self.proj, d)
        self.assertEqual(self.agents(), text)

    def test_every_workflow_row_has_fallback(self):
        self.web()
        pi.generate(self.proj, pi.detect(self.proj))
        rows = [l for l in self.agents().splitlines() if l.startswith("| ") and "---" not in l and "Stage" not in l]
        self.assertGreaterEqual(len(rows), 9)
        for l in rows:
            cells = [c.strip() for c in l.strip("|").split("|")]
            self.assertEqual(len(cells), 3, l)
            self.assertTrue(cells[2], l)

    def test_existing_agents_without_markers_is_appended_not_lost(self):
        (self.proj / "AGENTS.md").write_text("# Mine\nkeep this line\n")
        pi.generate(self.proj, pi.detect(self.proj))
        t = self.agents()
        self.assertTrue(t.startswith("# Mine\nkeep this line"))
        self.assertIn(pi.BEGIN, t)

    def test_refresh_replaces_only_block(self):
        pi.generate(self.proj, pi.detect(self.proj))
        t = self.agents().replace(pi.TODO + ": 2-4 sentences", "A real overview")
        t = t.replace("Never skip a stage", "STALE TEXT")
        (self.proj / "AGENTS.md").write_text(t)
        pi.generate(self.proj, pi.detect(self.proj))
        t2 = self.agents()
        self.assertIn("A real overview", t2)
        self.assertNotIn("STALE TEXT", t2)
        self.assertEqual(t2.count(pi.BEGIN), 1)

    def test_claude_md_content_is_migrated_with_demoted_headings(self):
        (self.proj / "CLAUDE.md").write_text("# Rules\n- be nice\n```\n# not a heading\n```\n")
        pi.generate(self.proj, pi.detect(self.proj))
        t = self.agents()
        self.assertIn("## Migrated from CLAUDE.md", t)
        self.assertIn("### Rules", t)
        self.assertIn("\n# not a heading\n", t)
        self.assertEqual((self.proj / "CLAUDE.md").read_text(), "@AGENTS.md\n")

    def test_graphify_only_claude_md_is_not_migrated(self):
        (self.proj / "CLAUDE.md").write_text("## graphify\n\nrules\n")
        pi.generate(self.proj, pi.detect(self.proj))
        self.assertNotIn("Migrated from CLAUDE.md", self.agents())

    def test_symlink_is_refused(self):
        (self.proj / "real.md").write_text("x")
        (self.proj / "AGENTS.md").symlink_to(self.proj / "real.md")
        r = pi.generate(self.proj, pi.detect(self.proj))
        self.assertTrue(r["errors"])
        self.assertEqual((self.proj / "real.md").read_text(), "x")

    def test_backup_created_for_existing_files(self):
        self.git_init()
        (self.proj / "AGENTS.md").write_text("# old\n")
        pi.generate(self.proj, pi.detect(self.proj))
        self.assertTrue(list((self.proj / ".git" / "project-init-backup").rglob("AGENTS.md")))

    def test_dry_run_changes_nothing(self):
        pi.generate(self.proj, pi.detect(self.proj), dry_run=True)
        self.assertFalse((self.proj / "AGENTS.md").exists())


class TestInstallPlan(Base):
    def pf(self, sp="installed", ag="installed", mk_sp=True, mk_ag=True, claude="/x/claude",
           gcli="/x/graphify", gskill=True, uv=False, pipx=False):
        return {"claude_cli": claude,
                "plugins": {"superpowers": {"state": sp, "ids": ["superpowers@superpowers-marketplace"], "marketplace_known": mk_sp},
                            "agent-skills": {"state": ag, "ids": ["agent-skills@addy-agent-skills"], "marketplace_known": mk_ag}},
                "graphify": {"cli": gcli, "skill": gskill, "uv": uv, "pipx": pipx}}

    def cmds(self, **kw):
        return [(s["id"], " ".join(s["cmd"]) if s.get("cmd") else s.get("skip")) for s in pi.install_plan(self.pf(**kw))]

    def test_all_present_is_empty(self):
        self.assertEqual(self.cmds(), [])

    def test_missing_with_known_marketplace(self):
        self.assertEqual(self.cmds(sp="missing"), [("superpowers", "claude plugin install superpowers@superpowers-marketplace")])

    def test_missing_with_unknown_marketplace_adds_it_first(self):
        got = self.cmds(ag="missing", mk_ag=False)
        self.assertEqual(got[0][1], "claude plugin marketplace add addyosmani/agent-skills")
        self.assertEqual(got[1][1], "claude plugin install agent-skills@addy-agent-skills")

    def test_both_missing(self):
        self.assertEqual(len(self.cmds(sp="missing", ag="missing", mk_sp=False, mk_ag=False)), 4)

    def test_disabled_is_enabled_not_reinstalled(self):
        self.assertEqual(self.cmds(sp="disabled"), [("superpowers", "claude plugin enable superpowers@superpowers-marketplace")])

    def test_no_claude_cli_skips_with_reason(self):
        got = pi.install_plan(self.pf(sp="missing", ag="missing", claude=None))
        self.assertTrue(all(s["cmd"] is None and "AGENTS.md fallbacks" in s["skip"] for s in got))

    def test_graphify_installer_choice(self):
        self.assertEqual(self.cmds(gcli=None, uv=True)[0][1], "uv tool install graphifyy")
        self.assertEqual(self.cmds(gcli=None, pipx=True)[0][1], "pipx install graphifyy")
        self.assertIn("-m pip install --user graphifyy", self.cmds(gcli=None)[0][1])
        self.assertEqual(self.cmds(gcli=None, uv=True)[1][1], "graphify install")

    def test_graphify_skill_only(self):
        self.assertEqual(self.cmds(gskill=False), [("graphify-skill", "graphify install")])

    def test_only_filter(self):
        got = pi.install_plan(self.pf(sp="missing", ag="missing"), only={"agent-skills"})
        self.assertEqual([s["id"] for s in got], ["agent-skills"])

    def test_plugin_state_reads_files(self):
        (self.cdir / "plugins" / "installed_plugins.json").write_text(json.dumps(
            {"plugins": {"superpowers@superpowers-marketplace": [{}], "agent-skills@addy-agent-skills": [{}]}}))
        (self.cdir / "plugins" / "known_marketplaces.json").write_text(json.dumps(
            {"superpowers-marketplace": {}, "addy-agent-skills": {}}))
        (self.cdir / "settings.json").write_text(json.dumps({"enabledPlugins": {"agent-skills@addy-agent-skills": False}}))
        st = pi.plugin_state(self.cdir)
        self.assertEqual(st["superpowers"]["state"], "installed")
        self.assertEqual(st["agent-skills"]["state"], "disabled")

    def test_plugin_state_empty_dir(self):
        st = pi.plugin_state(self.cdir)
        self.assertEqual({k: v["state"] for k, v in st.items()}, {"superpowers": "missing", "agent-skills": "missing"})

    def test_install_needs_yes_and_runs_nothing_without_it(self):
        self.stub("claude", CLAUDE_STUB)
        rc = pi.main(["install", str(self.proj)])
        self.assertEqual(rc, 3)
        self.assertNotIn("claude plugin", self.log.read_text())

    def test_flags_work_before_or_after_the_path(self):
        self.stub("claude", CLAUDE_STUB)
        for argv in (["install", "--yes", str(self.proj), "--only", "superpowers"],
                     ["install", str(self.proj), "--yes", "--only", "superpowers"]):
            self.log.write_text("")
            self.assertEqual(pi.main(argv), 0, argv)
            self.assertIn("claude plugin install superpowers@superpowers-marketplace", self.log.read_text())

    def test_child_install_uses_the_same_config_dir_as_the_script(self):
        self.stub("claude", '#!/bin/sh\necho "CFG=$CLAUDE_CONFIG_DIR" >> "$STUB_LOG"\n')
        pi.main(["install", str(self.proj), "--yes", "--only", "superpowers"])
        self.assertIn("CFG=%s" % self.cdir, self.log.read_text())

    def test_install_with_yes_runs_commands(self):
        self.stub("claude", CLAUDE_STUB)
        rc = pi.main(["install", str(self.proj), "--yes", "--only", "superpowers,agent-skills"])
        self.assertEqual(rc, 0)
        log = self.log.read_text()
        self.assertIn("claude plugin marketplace add obra/superpowers-marketplace", log)
        self.assertIn("claude plugin install agent-skills@addy-agent-skills", log)


class TestWire(Base):
    def setUp(self):
        super().setUp()
        self.stub("graphify", GRAPHIFY_STUB)
        self.git_init()
        pi.generate(self.proj, pi.detect(self.proj))

    def test_full_wiring(self):
        r = pi.wire(self.proj)
        self.assertEqual((self.proj / "CLAUDE.md").read_text(), "@AGENTS.md\n")
        settings = (self.proj / ".claude" / "settings.json").read_text()
        self.assertNotIn("/abs/bin", settings)
        self.assertIn("command -v graphify", settings)
        self.assertTrue((self.proj / ".git" / "hooks" / "post-commit").exists())
        self.assertTrue((self.proj / "graphify-out" / "graph.json").exists())
        gi = (self.proj / ".gitignore").read_text()
        for line in pi.GITIGNORE_LINES:
            self.assertIn(line, gi)
        self.assertEqual(r["warnings"], [])

    def test_wire_is_idempotent(self):
        pi.wire(self.proj)
        before = (self.proj / ".gitignore").read_text(), (self.proj / ".claude" / "settings.json").read_text()
        pi.wire(self.proj)
        after = (self.proj / ".gitignore").read_text(), (self.proj / ".claude" / "settings.json").read_text()
        self.assertEqual(before, after)

    def test_failed_graph_build_is_reported_not_swallowed(self):
        os.environ["STUB_FAIL_UPDATE"] = "1"
        r = pi.wire(self.proj)
        self.assertEqual([s for s in r["steps"] if s["id"] == "graph"][0]["status"], "FAILED")
        self.assertTrue(any("FAILED" in w for w in r["warnings"]))
        self.assertEqual(pi.main(["wire", str(self.proj)]), 1)

    def test_existing_graph_is_not_rebuilt(self):
        (self.proj / "graphify-out").mkdir()
        (self.proj / "graphify-out" / "graph.json").write_text("{}")
        pi.wire(self.proj)
        self.assertNotIn("update .", self.log.read_text())

    def test_without_graphify_degrades_gracefully(self):
        (self.bin / "graphify").unlink()
        r = pi.wire(self.proj)
        self.assertTrue(r["warnings"])
        self.assertFalse((self.proj / "graphify-out").exists())
        self.assertIn("graphify-out/cache/", (self.proj / ".gitignore").read_text())

    def test_non_git_skips_git_hooks_with_warning(self):
        other = self.tmp / "nogit"
        other.mkdir()
        pi.generate(other, pi.detect(other))
        r = pi.wire(other)
        self.assertTrue(any("Not a git repository" in w for w in r["warnings"]))

    def test_dry_run_changes_nothing(self):
        pi.wire(self.proj, dry_run=True)
        self.assertFalse((self.proj / ".gitignore").exists())
        self.assertEqual(self.log.read_text(), "")


class TestCheck(Base):
    def setUp(self):
        super().setUp()
        self.stub("graphify", GRAPHIFY_STUB)
        self.git_init()
        pi.generate(self.proj, pi.detect(self.proj))
        pi.wire(self.proj)

    def status(self, r, i):
        return [c["status"] for c in r["checks"] if c["id"] == i][0]

    def test_healthy(self):
        r = pi.check(self.proj)
        self.assertTrue(r["ok"], r)
        self.assertEqual(self.status(r, "git-hooks"), "PASS")

    def test_missing_clone_hooks_warn_and_fix_repairs(self):
        (self.proj / ".git" / "hooks" / "post-commit").unlink()
        self.assertEqual(self.status(pi.check(self.proj), "git-hooks"), "WARN")
        pi.check(self.proj, fix=True)
        self.assertEqual(self.status(pi.check(self.proj), "git-hooks"), "PASS")

    def test_absolute_hook_path_fails(self):
        (self.proj / ".claude" / "settings.json").write_text(
            json.dumps({"hooks": {"PreToolUse": [{"hooks": [{"type": "command", "command": "/Users/x/graphify hook-guard read"}]}]}}))
        r = pi.check(self.proj)
        self.assertFalse(r["ok"])
        self.assertEqual(self.status(r, "claude-hooks"), "FAIL")

    def test_claude_md_with_extra_content_fails(self):
        (self.proj / "CLAUDE.md").write_text("@AGENTS.md\nextra\n")
        self.assertEqual(self.status(pi.check(self.proj), "claude-md"), "FAIL")

    def test_no_todo_lives_inside_managed_block(self):
        for setup in (self.unity, self.web):
            pass
        block = pi.build_block(pi.detect(self.proj), self.proj)
        self.assertNotIn(pi.TODO, block)

    def test_unresolved_todos_warn(self):
        self.assertEqual(self.status(pi.check(self.proj), "todos"), "WARN")


class TestBlindspots(Base):
    def ids(self):
        return {b["id"] for b in pi.blindspots(self.proj, pi.detect(self.proj))}

    def test_unity_missing_meta_and_tests(self):
        self.unity(meta=False)
        ids = self.ids()
        self.assertIn("unity-meta", ids)
        self.assertIn("unity-no-tests", ids)
        self.assertIn("no-git", ids)

    def test_unity_with_meta_has_no_meta_finding(self):
        self.unity(meta=True)
        self.assertNotIn("unity-meta", self.ids())

    def test_tracked_secret_flagged(self):
        self.git_init()
        (self.proj / ".env").write_text("A=1")
        sh(["git", "add", "-f", ".env"], self.proj)
        self.assertIn("secrets-tracked", self.ids())

    def test_unignored_env_flagged(self):
        self.git_init()
        (self.proj / ".env").write_text("A=1")
        self.assertIn("secrets-unignored", self.ids())

    def test_web_without_test_script(self):
        self.web(scripts={"build": "x"})
        self.assertIn("web-no-test", self.ids())

    def test_no_stack(self):
        self.assertIn("no-stack", self.ids())


class TestInit(Base):
    def test_init_end_to_end_json(self):
        self.stub("graphify", GRAPHIFY_STUB)
        self.stub("claude", CLAUDE_STUB)
        self.git_init()
        self.web(scripts={"test": "vitest", "lint": "eslint .", "build": "vite build"})
        out = subprocess.run([sys.executable, str(Path(pi.__file__)), "init", str(self.proj), "--no-graph"],
                             stdout=subprocess.PIPE, universal_newlines=True, env=os.environ)
        data = json.loads(out.stdout)
        self.assertEqual(out.returncode, 0, out.stdout)
        self.assertEqual(data["detect"]["primary"], "web")
        self.assertTrue(data["needs_install_confirmation"])
        self.assertEqual(len(data["todos"]), 3)
        self.assertTrue(data["blindspots"])
        self.assertNotIn("claude plugin", self.log.read_text())


if __name__ == "__main__":
    unittest.main()
