import json
import re
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
REPO = PLUGIN.parents[1]
SKILLS = ["create-new", "save-works", "restore-works"]


def test_manifest_name():
    data = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert data["name"] == "welly-orchestrator"
    assert data["version"] == "0.1.0"
    assert data["author"]["name"] == "Welly Corp"


def test_three_skills_have_frontmatter():
    for name in SKILLS:
        text = (PLUGIN / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
        m = re.match(r"---\n(.*?)\n---\n", text, re.S)
        assert m, name
        fm = dict(line.split(":", 1) for line in m.group(1).splitlines() if ":" in line)
        assert fm["name"].strip() == name
        assert fm["description"].strip()


def test_marketplace_lists_plugin():
    data = json.loads((REPO / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    entry = [p for p in data["plugins"] if p["name"] == "welly-orchestrator"]
    assert len(entry) == 1
    assert entry[0]["source"] == "./plugins/welly-orchestrator"


def test_descriptions_are_valid_yaml_scalars():
    # Plain scalars break on ': ' and inner quotes; require one double-quoted line without inner quotes.
    for name in SKILLS:
        text = (PLUGIN / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
        line = [x for x in text.split("\n") if x.startswith("description:")][0]
        value = line.split(":", 1)[1].strip()
        assert value.startswith('"') and value.endswith('"'), name
        assert '"' not in value[1:-1], name
        assert "\\" not in value, name
