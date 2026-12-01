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
