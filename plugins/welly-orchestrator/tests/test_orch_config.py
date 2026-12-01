import json
from pathlib import Path

import pytest

import orch

PLUGIN = Path(__file__).resolve().parents[1]


def good_cfg(**over):
    cfg = {
        "version": 1,
        "stack": "web",
        "profile": "web-cloudflare",
        "language": "vi",
        "vcs": {"host": "gitlab", "cli": "glab", "baseBranch": "main",
                "branchPattern": "sprint/*", "protectedBranches": ["main"]},
        "gates": [{"name": "typecheck", "cmd": "corepack pnpm typecheck"}],
        "neverDo": [],
        "secrets": {"extraPatterns": [], "forbiddenReadPaths": [".env*"]},
        "docs": {"plans": "docs/plans", "specs": "docs/specs", "notes": "docs/notes"},
        "release": {"doNotTouch": []},
        "externalSystems": [],
        "heartbeat": {"cron": "17,47 * * * *", "enabled": True},
        "mergeAuthority": "report-only",
    }
    cfg.update(over)
    return cfg


def write(tmp_path, cfg):
    p = tmp_path / "orchestrator.json"
    p.write_text(json.dumps(cfg), encoding="utf-8")
    return p


def test_validate_ok(tmp_path):
    r = orch.validate_config(write(tmp_path, good_cfg()))
    assert r == {"ok": True, "errors": [], "mergeAuthority": "report-only"}


def test_validate_auto_is_kept(tmp_path):
    r = orch.validate_config(write(tmp_path, good_cfg(mergeAuthority="auto")))
    assert r["ok"] is True and r["mergeAuthority"] == "auto"


def test_validate_rejects_bad_stack(tmp_path):
    r = orch.validate_config(write(tmp_path, good_cfg(stack="desktop")))
    assert r["ok"] is False
    assert any("stack" in e for e in r["errors"])


def test_validate_missing_merge_authority_is_report_only(tmp_path):
    cfg = good_cfg()
    del cfg["mergeAuthority"]
    r = orch.validate_config(write(tmp_path, cfg))
    assert r["mergeAuthority"] == "report-only"
    assert r["ok"] is False
    assert any("mergeAuthority" in e for e in r["errors"])


@pytest.mark.parametrize("bad", ["AUTO", "yes", True, 1, None, ""])
def test_validate_bad_merge_authority_value(tmp_path, bad):
    r = orch.validate_config(write(tmp_path, good_cfg(mergeAuthority=bad)))
    assert r["mergeAuthority"] == "report-only"
    assert any("mergeAuthority" in e for e in r["errors"])


def test_validate_unreadable_file(tmp_path):
    r = orch.validate_config(tmp_path / "missing.json")
    assert r["ok"] is False and r["mergeAuthority"] == "report-only"
    p = tmp_path / "bad.json"
    p.write_text("{not json", encoding="utf-8")
    assert orch.validate_config(p)["ok"] is False


def test_validate_bad_version_and_vcs(tmp_path):
    r = orch.validate_config(write(tmp_path, good_cfg(version=2)))
    assert any("version" in e for e in r["errors"])
    vcs = good_cfg()["vcs"]
    vcs["cli"] = "svn"
    r = orch.validate_config(write(tmp_path, good_cfg(vcs=vcs)))
    assert any("vcs.cli" in e for e in r["errors"])


def make(tmp_path, *files):
    for f in files:
        p = tmp_path / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x", encoding="utf-8")
    return tmp_path


def test_detect_web(tmp_path):
    r = orch.detect_stack(make(tmp_path, "wrangler.jsonc", "pnpm-workspace.yaml", "package.json"))
    assert r["stack"] == "web" and r["profiles"] == ["web-cloudflare"]
    assert "wrangler.jsonc" in r["evidence"]


def test_detect_android(tmp_path):
    r = orch.detect_stack(make(tmp_path, "app/build.gradle.kts", "app/src/main/AndroidManifest.xml"))
    assert r["stack"] == "app" and r["profiles"] == ["android-gradle"]


def test_detect_unity(tmp_path):
    r = orch.detect_stack(make(tmp_path, "ProjectSettings/ProjectVersion.txt"))
    assert r["stack"] == "game" and r["profiles"] == ["unity-game"]


def test_detect_mixed_reports_both(tmp_path):
    r = orch.detect_stack(make(tmp_path, "ProjectSettings/ProjectVersion.txt", "wrangler.jsonc"))
    assert r["stack"] == "mixed"
    assert sorted(r["profiles"]) == ["unity-game", "web-cloudflare"]
    assert "wrangler.jsonc" in r["evidence"]
    assert "ProjectSettings/ProjectVersion.txt" in r["evidence"]


def test_detect_unknown(tmp_path):
    r = orch.detect_stack(make(tmp_path, "README.md"))
    assert r == {"stack": "unknown", "profiles": [], "evidence": []}


@pytest.mark.parametrize("name", ["web-cloudflare", "android-gradle", "unity-game"])
def test_profiles_pass_schema(tmp_path, name):
    profile = json.loads((PLUGIN / "profiles" / f"{name}.json").read_text(encoding="utf-8"))
    cfg = dict(profile)
    cfg["mergeAuthority"] = "report-only"
    r = orch.validate_config(write(tmp_path, cfg))
    assert r["ok"] is True, r["errors"]
    assert profile["profile"] == name


def test_unity_profile_marked_unverified():
    p = json.loads((PLUGIN / "profiles" / "unity-game.json").read_text(encoding="utf-8"))
    assert p["verified"] is False


def test_web_profile_gates_use_corepack():
    p = json.loads((PLUGIN / "profiles" / "web-cloudflare.json").read_text(encoding="utf-8"))
    cmds = [g["cmd"] for g in p["gates"]]
    assert cmds and all(c.startswith("corepack pnpm") for c in cmds)


def test_cli_validate_and_detect(tmp_path, capsys):
    p = write(tmp_path, good_cfg())
    assert orch.main(["validate-config", str(p)]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
    assert orch.main(["detect", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out)["stack"] == "unknown"
    p.write_text(json.dumps(good_cfg(stack="x")), encoding="utf-8")
    assert orch.main(["validate-config", str(p)]) == 1


def test_detect_ignores_claude_worktrees(tmp_path):
    make(tmp_path, "wrangler.jsonc", ".claude/worktrees/s1/app/src/main/AndroidManifest.xml")
    r = orch.detect_stack(tmp_path)
    assert r["stack"] == "web"
    assert not any(e.startswith(".claude") for e in r["evidence"])


def test_detect_unity_in_subfolder_with_web_is_mixed(tmp_path):
    r = orch.detect_stack(make(tmp_path, "wrangler.jsonc", "game/ProjectSettings/ProjectVersion.txt"))
    assert r["stack"] == "mixed"
    assert "unity-game" in r["profiles"]


def test_detect_unity_with_android_plugin_manifest_is_game(tmp_path):
    r = orch.detect_stack(make(tmp_path, "ProjectSettings/ProjectVersion.txt",
                               "Assets/Plugins/Android/AndroidManifest.xml"))
    assert r["stack"] == "game" and r["profiles"] == ["unity-game"]
