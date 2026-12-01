import json
import os
import subprocess
from pathlib import Path

import pytest

import orch


def git(repo, *args):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True)
    return r.stdout.strip()


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    git(r, "init", "-b", "main")
    git(r, "config", "user.email", "t@example.org")
    git(r, "config", "user.name", "t")
    git(r, "config", "core.autocrlf", "false")
    (r / "a.txt").write_text("one\n", encoding="utf-8")
    git(r, "add", "-A")
    git(r, "commit", "-m", "init")
    return r


def commit(repo, name, text="x\n"):
    (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "add " + name)
    return git(repo, "rev-parse", "HEAD")


def test_snapshot_branches_and_dirty(repo, tmp_path):
    git(repo, "checkout", "-b", "sprint/s1")
    commit(repo, "s1.txt")
    commit(repo, "s1b.txt")
    git(repo, "checkout", "main")
    commit(repo, "m.txt")
    git(repo, "branch", "sprint/merged", "main")
    wt = tmp_path / "wt"
    git(repo, "worktree", "add", str(wt), "-b", "sprint/s2", "main")
    (wt / "a.txt").write_text("edited secret-looking content\n", encoding="utf-8")
    (wt / "new.txt").write_text("n\n", encoding="utf-8")

    snap = orch.snapshot(repo, "main")
    assert snap["base"] == git(repo, "rev-parse", "main")
    by = {b["name"]: b for b in snap["branches"]}
    assert by["sprint/s1"]["ahead"] == 2 and by["sprint/s1"]["behind"] == 1
    assert by["sprint/s1"]["merged"] is False and by["sprint/s1"]["onRemote"] is False
    assert by["sprint/merged"]["merged"] is True
    w = [x for x in snap["worktrees"] if x["branch"] == "sprint/s2"]
    assert len(w) == 1
    assert sorted(w[0]["dirtyFiles"]) == ["a.txt", "new.txt"]
    assert "secret-looking" not in json.dumps(snap)


def test_gate_worktree_exact_sha(repo):
    sha = commit(repo, "b.txt")
    commit(repo, "c.txt")
    r = orch.gate_worktree(repo, sha)
    try:
        wt = Path(r["path"])
        assert git(wt, "rev-parse", "HEAD") == sha
        assert (wt / "b.txt").exists() and not (wt / "c.txt").exists()
        assert git(wt, "status", "--porcelain") == ""
    finally:
        orch.gate_worktree(repo, sha, remove=True)


def test_gate_worktree_wrong_sha_errors(repo):
    with pytest.raises(ValueError):
        orch.gate_worktree(repo, "0" * 40)


def test_gate_worktree_dirty_errors(repo):
    sha = commit(repo, "b.txt")
    r = orch.gate_worktree(repo, sha)
    try:
        wt = Path(r["path"])
        (wt / "stray.txt").write_text("dirty\n", encoding="utf-8")
        with pytest.raises(ValueError):
            orch.verify_worktree(wt, sha)
        other = commit(repo, "d.txt")
        (wt / "stray.txt").unlink()
        with pytest.raises(ValueError):
            orch.verify_worktree(wt, other)
    finally:
        orch.gate_worktree(repo, sha, remove=True)


def test_gate_worktree_remove_leaves_nothing(repo):
    sha = commit(repo, "b.txt")
    wt = Path(orch.gate_worktree(repo, sha)["path"])
    deep = wt
    for _ in range(7):
        deep = deep / ("d" * 50)
    if os.name == "nt":
        os.makedirs("\\\\?\\" + str(deep))
        with open("\\\\?\\" + str(deep / "f.txt"), "w") as fh:
            fh.write("x")
    else:
        deep.mkdir(parents=True)
        (deep / "f.txt").write_text("x")
    assert len(str(deep)) > 260
    orch.gate_worktree(repo, sha, remove=True)
    assert not wt.exists()
    assert str(wt).replace("\\", "/") not in git(repo, "worktree", "list").replace("\\", "/")


CFG = {"vcs": {"baseBranch": "main", "branchPattern": "sprint/*"}, "mergeAuthority": "auto"}


def mr(**over):
    base = {"source_branch": "sprint/s1-x", "target_branch": "main", "draft": False,
            "detailed_merge_status": "mergeable", "sha": "a" * 40}
    base.update(over)
    return base


def test_eligible_ok():
    assert orch.eligible_mr(mr(), CFG) == {"eligible": True, "reasons": []}


@pytest.mark.parametrize("over,cfg_over,word", [
    ({"source_branch": "claude/x"}, {}, "source"),
    ({"target_branch": "release"}, {}, "target"),
    ({"draft": True}, {}, "draft"),
    ({"detailed_merge_status": "conflict"}, {}, "status"),
    ({"sha": ""}, {}, "sha"),
    ({}, {"mergeAuthority": "report-only"}, "mergeAuthority"),
    ({}, {"mergeAuthority": None}, "mergeAuthority"),
    ({}, {"mergeAuthority": "AUTO"}, "mergeAuthority"),
])
def test_eligible_rejects(over, cfg_over, word):
    cfg = {**CFG, **cfg_over}
    r = orch.eligible_mr(mr(**over), cfg)
    assert r["eligible"] is False
    assert any(word in reason for reason in r["reasons"])


def test_eligible_rejects_missing_merge_authority():
    cfg = {"vcs": CFG["vcs"]}
    r = orch.eligible_mr(mr(), cfg)
    assert r["eligible"] is False and any("mergeAuthority" in x for x in r["reasons"])


def test_config_trusted_matches_base(repo):
    cfg = repo / ".welly" / "orchestrator.json"
    cfg.parent.mkdir()
    cfg.write_text('{"a": 1}\n', encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "cfg")
    assert orch.config_trusted(repo, cfg, "main") == {"trusted": True}


def test_config_untrusted_when_edited(repo):
    cfg = repo / ".welly" / "orchestrator.json"
    cfg.parent.mkdir()
    cfg.write_text('{"mergeAuthority": "report-only"}\n', encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "cfg")
    cfg.write_text('{"mergeAuthority": "auto"}\n', encoding="utf-8")
    assert orch.config_trusted(repo, cfg, "main") == {"trusted": False}


def test_config_untrusted_when_missing_at_base(repo):
    cfg = repo / ".welly" / "orchestrator.json"
    cfg.parent.mkdir()
    cfg.write_text("{}\n", encoding="utf-8")
    assert orch.config_trusted(repo, cfg, "main") == {"trusted": False}


def test_cli_eligible_and_trusted(repo, tmp_path, capsys):
    m = tmp_path / "mr.json"
    c = repo / ".welly" / "orchestrator.json"
    c.parent.mkdir()
    m.write_text(json.dumps(mr()), encoding="utf-8")
    c.write_text(json.dumps(CFG), encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "cfg")
    args = ["eligible-mr", str(m), str(c), "--repo", str(repo)]
    assert orch.main(args + ["--base", "main"]) == 0
    assert json.loads(capsys.readouterr().out)["eligible"] is True
    # fail closed: no --base means the config cannot be verified
    assert orch.main(args) == 1
    capsys.readouterr()
    c.write_text(json.dumps({**CFG, "mergeAuthority": "report-only"}), encoding="utf-8")
    assert orch.main(["eligible-mr", str(m), str(c)]) == 1


def test_cli_gate_worktree_roundtrip(repo, capsys):
    sha = git(repo, "rev-parse", "HEAD")
    assert orch.main(["gate-worktree", sha, "--repo", str(repo)]) == 0
    path = json.loads(capsys.readouterr().out)["path"]
    assert Path(path).is_dir()
    assert orch.main(["gate-worktree", sha, "--remove", "--repo", str(repo)]) == 0
    capsys.readouterr()
    assert not Path(path).exists()
    assert orch.main(["gate-worktree", "0" * 40, "--repo", str(repo)]) == 1


def test_cli_snapshot(repo, capsys):
    assert orch.main(["snapshot", "--repo", str(repo), "--base", "main"]) == 0
    assert "branches" in json.loads(capsys.readouterr().out)


def test_gate_remove_handles_readonly_files(repo):
    import stat
    sha = commit(repo, "b.txt")
    wt = Path(orch.gate_worktree(repo, sha)["path"])
    deep = wt
    for _ in range(7):
        deep = deep / ("d" * 50)
    pre = "\\\\?\\" if os.name == "nt" else ""
    os.makedirs(pre + str(deep))
    f = pre + str(deep / "ro.txt")
    with open(f, "w") as fh:
        fh.write("x")
    os.chmod(f, stat.S_IREAD)
    orch.gate_worktree(repo, sha, remove=True)
    assert not wt.exists()
    again = orch.gate_worktree(repo, sha)
    assert Path(again["path"]).is_dir()
    orch.gate_worktree(repo, sha, remove=True)


def test_eligible_untrusted_config_is_report_only():
    r = orch.eligible_mr(mr(), CFG, trusted=False)
    assert r["eligible"] is False and any("config" in x for x in r["reasons"])


def test_eligible_accepts_github_field_names():
    gh = {"headRefName": "sprint/s1-x", "baseRefName": "main", "isDraft": False,
          "mergeStateStatus": "CLEAN", "headRefOid": "b" * 40}
    assert orch.eligible_mr(gh, CFG) == {"eligible": True, "reasons": []}
    assert orch.eligible_mr({**gh, "isDraft": True}, CFG)["eligible"] is False
    assert orch.eligible_mr({**gh, "mergeStateStatus": "DIRTY"}, CFG)["eligible"] is False


def test_cli_eligible_forces_report_only_when_config_edited(repo, tmp_path, capsys):
    cfg = repo / ".welly" / "orchestrator.json"
    cfg.parent.mkdir()
    cfg.write_text(json.dumps({**CFG, "mergeAuthority": "report-only"}), encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "cfg")
    cfg.write_text(json.dumps(CFG), encoding="utf-8")  # edited to auto, uncommitted
    m = tmp_path / "mr.json"
    m.write_text(json.dumps(mr()), encoding="utf-8")
    assert orch.main(["eligible-mr", str(m), str(cfg), "--repo", str(repo), "--base", "main"]) == 1
    assert json.loads(capsys.readouterr().out)["eligible"] is False
    git(repo, "checkout", "--", ".welly/orchestrator.json")
    cfg.write_text(json.dumps({**CFG, "mergeAuthority": "report-only"}), encoding="utf-8")
