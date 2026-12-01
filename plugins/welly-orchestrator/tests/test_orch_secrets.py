import json

import pytest

import orch

# Fake secrets are assembled at runtime so this file never contains a scannable literal.
FAKES = {
    "encryption_key": "ENCRYPTION_" + "KEY=" + "Zm9vYmFyYmF6cXV4MTIzNDU2",
    "password": "Pass" + "word: " + "hunter2hunter2",
    "token": "API_" + "TOKEN=" + "abcdef0123456789",
    "gocspx": "GOC" + "SPX-" + "abcdefghijklmnopqrstuvwx",
    "aws": "AK" + "IA" + "ABCDEFGHIJKLMNOP",
    "ya29": "ya" + "29." + "a0AfH6SMBxxxxxxxxxxxxxxxx",
    "jwt": "ey" + "JhbGciOiJIUzI1NiJ9." + "eyJzdWIiOiIxMjM0NTYifQ." + "abc123def456ghi789",
    "pem": "-----BEGIN " + "PRIVATE KEY-----",
    "private_key": '"private_' + 'key": "xxxxxxxx"',
    "glpat": "glp" + "at-" + "abcdefghij0123456789",
}


def put(tmp_path, name, text):
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def test_memory_key_windows():
    path = r"C:\Users\Admin\Documents\Game Development\Website\admob-intelligence"
    assert orch.memory_key(path) == "C--Users-Admin-Documents-Game-Development-Website-admob-intelligence"


def test_memory_key_posix_and_symbols():
    assert orch.memory_key("/Users/x/My_App (v2)/é.proj") == "-Users-x-My-App--v2----proj"


@pytest.mark.parametrize("kind", sorted(FAKES))
def test_scan_finds_each_pattern(tmp_path, kind):
    put(tmp_path, "notes.txt", "ok line\n" + FAKES[kind] + "\n")
    r = orch.scan_secrets(tmp_path)
    assert r == [{"file": "notes.txt", "line": 2, "kind": "secret"}]


def test_scan_never_returns_values(tmp_path, capsys):
    put(tmp_path, "a.md", "\n".join(FAKES.values()) + "\nmail ten@example.com\n")
    r = orch.scan_secrets(tmp_path)
    blob = json.dumps(r)
    for v in FAKES.values():
        assert v not in blob
        assert v.split("=")[-1].strip() not in blob
    assert "ten@example.com" not in blob
    assert all(set(item) == {"file", "line", "kind"} for item in r)
    orch.main(["scan-secrets", str(tmp_path)])
    out = capsys.readouterr().out
    for v in FAKES.values():
        assert v not in out
    assert "ten@example.com" not in out


def test_scan_email_real_vs_false_positive(tmp_path):
    put(tmp_path, "m.txt", "ten@example.com\n")
    put(tmp_path, "i.txt", "see icon@2x.png and logo@3x.webp\n")
    put(tmp_path, "g.txt", "git clone git@git.example.com:team/repo.git\n")
    put(tmp_path, "c.txt", "Co-Authored-By: Claude <noreply@anthropic.com>\n")
    r = orch.scan_secrets(tmp_path)
    assert r == [{"file": "m.txt", "line": 1, "kind": "email"}]


def test_scan_false_alarm_sentence_is_flagged_then_clearable(tmp_path):
    secretish = "ENCRYPTION_" + "KEY: " + "abc123xyz"
    f = put(tmp_path, "rules.md", "không bao giờ xoay " + secretish + "\n")
    assert orch.scan_secrets(tmp_path) == [{"file": "rules.md", "line": 1, "kind": "secret"}]
    f.write_text("không bao giờ xoay <đã ẩn>\n", encoding="utf-8")
    assert orch.scan_secrets(tmp_path) == []


def test_scan_placeholders_are_not_secrets(tmp_path):
    put(tmp_path, "e.md", "API_" + "TOKEN=<your token>\nPass" + "word: ${PASSWORD}\n")
    assert orch.scan_secrets(tmp_path) == []


def test_scan_keywords_case_insensitive(tmp_path):
    put(tmp_path, "k.txt", "api_" + "token = abcdef0123456789\n")
    assert len(orch.scan_secrets(tmp_path)) == 1


def test_scan_extra_patterns(tmp_path):
    put(tmp_path, "x.txt", "internal-" + "ZZ-12345\n")
    assert orch.scan_secrets(tmp_path) == []
    r = orch.scan_secrets(tmp_path, [r"internal-ZZ-\d+"])
    assert r == [{"file": "x.txt", "line": 1, "kind": "secret"}]


def test_scan_skips_binary_and_git(tmp_path):
    (tmp_path / "bin.dat").write_bytes(b"\x00\x01" + FAKES["aws"].encode())
    put(tmp_path, ".git/config", FAKES["aws"] + "\n")
    put(tmp_path, "node_modules/x/index.js", FAKES["aws"] + "\n")
    assert orch.scan_secrets(tmp_path) == []


def test_scan_exit_code(tmp_path):
    put(tmp_path, "clean.txt", "nothing here\n")
    assert orch.main(["scan-secrets", str(tmp_path)]) == 0
    put(tmp_path, "dirty.txt", FAKES["aws"] + "\n")
    assert orch.main(["scan-secrets", str(tmp_path)]) == 1


def test_scan_exit_code_with_extra_flag(tmp_path):
    put(tmp_path, "x.txt", "internal-" + "ZZ-9\n")
    assert orch.main(["scan-secrets", str(tmp_path), "--extra", r"internal-ZZ-\d+"]) == 1


def test_cli_memory_key(capsys):
    assert orch.main(["memory-key", "/a b/c"]) == 0
    assert json.loads(capsys.readouterr().out) == {"key": "-a-b-c"}


@pytest.mark.parametrize("line", [
    '"pass' + 'word": "hunter2hunter2"',
    '"api_' + 'key": "sk_live_abcdef012345"',
    "Authorization: Bear" + "er abcdef0123456789abcdef",
    "gh" + "p_" + "a" * 36,
    "xo" + "xb-" + "1234567890-abcdefghij",
    "github_" + "pat_" + "a" * 30,
    'API_' + 'TOKEN="p$ssw0rdlong"',
])
def test_scan_more_secret_shapes(tmp_path, line):
    put(tmp_path, "m.md", line + "\n")
    assert orch.scan_secrets(tmp_path) == [{"file": "m.md", "line": 1, "kind": "secret"}]


def test_scan_oversize_file_is_reported_unscanned(tmp_path, monkeypatch):
    monkeypatch.setattr(orch, "MAX_SCAN_BYTES", 100)
    put(tmp_path, "big.md", "x" * 500)
    assert orch.scan_secrets(tmp_path) == [{"file": "big.md", "line": 0, "kind": "unscanned"}]
    assert orch.main(["scan-secrets", str(tmp_path)]) == 1


def test_scan_utf16_text_is_scanned(tmp_path):
    (tmp_path / "u.txt").write_bytes(("Pass" + "word: hunter2hunter2\n").encode("utf-16"))
    assert orch.scan_secrets(tmp_path) == [{"file": "u.txt", "line": 1, "kind": "secret"}]
