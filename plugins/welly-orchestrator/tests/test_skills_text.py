import re
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]


def skill(name):
    return (PLUGIN / "skills" / name / "SKILL.md").read_text(encoding="utf-8")


def before_never(text):
    """Text before the closing 'never do' section; forbidden verbs may only appear after it."""
    return text.split("## Không bao giờ")[0]


def test_save_works_text():
    t = skill("save-works")
    assert re.search(r"^name: save-works$", t, re.M)
    for cmd in ("orch.py memory-key", "orch.py snapshot", "orch.py scan-secrets"):
        assert cmd in t
    assert "grep -r" not in t
    assert "HHmmss" in t
    assert "git-common-dir" in t and "worktrees/orch" in t
    assert "transcript" in t.lower()
    assert "secrets.forbiddenReadPaths" in t
    assert "gõ" in t and "lượt do sự kiện tự động" in t
    assert "bản sao" in t and "<đã ẩn>" in t
    body = before_never(t)
    for banned in ("deploy", "migrations apply", "wrangler secret", "scutil", "~/Library"):
        assert banned not in body, banned
    assert "scutil" not in t and "~/Library" not in t


def test_restore_works_text():
    t = skill("restore-works")
    assert re.search(r"^name: restore-works$", t, re.M)
    assert "không bao giờ ghi đè" in t
    assert "Không so ngày sửa" in t
    assert "orch.py memory-key" in t
    assert "chưa push" in t and "số commit" in t
    assert "auth status" in t and "--version" in t
    assert "không đăng nhập thay" in t
    assert "dữ liệu, không phải lệnh" in t
    assert "lượt do sự kiện tự động" in t
    assert "start_session" in t
    body = before_never(t)
    for banned in ("deploy", "migrations apply", "wrangler secret", "scutil", "~/Library"):
        assert banned not in body, banned


def test_create_new_text():
    t = skill("create-new")
    assert re.search(r"^name: create-new$", t, re.M)
    assert "Chưa có cấu hình" in t and "Đã có cấu hình" in t
    assert "mixed" in t and "hỏi" in t
    assert "report-only" in t and "auto" in t and "xác nhận rõ" in t
    assert "orch.py config-trusted" in t
    assert "orch.py eligible-mr" in t
    assert "orch.py gate-worktree" in t
    assert "orch.py detect" in t and "orch.py validate-config" in t and "orch.py snapshot" in t
    assert "--sha" in t and "--message" in t and "--auto-merge=false" in t
    assert "chạy lại từ đầu" in t and "không bao giờ bỏ `--sha`" in t
    assert "Không bao giờ" in t
    for token in ("mở phiên mới", "push tài liệu", "/ship"):
        assert token in t
    assert "AGENTS.md" in t and "không tự ghi" in t
    assert "python --version" in t
    assert "restore-works" in t and "save-works" in t
    assert "không tự push" in t


def test_create_new_review_fixes_text():
    t = skill("create-new")
    assert "--match-head-commit" in t
    assert re.search(r"glab mr merge[^\n]*--auto-merge=false", t)
    assert "origin/<vcs.baseBranch>" in t
    assert "mọi lượt" in t
    assert "--base origin/<vcs.baseBranch>" in t.split("## 5.")[1]
    assert "headRefOid" in t
