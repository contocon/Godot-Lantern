"""Offline invariants. A trusted reviewer must still inspect each actual patch."""
from pathlib import Path
import re

BASE = Path(__file__).resolve().parents[1]


def test_windows_workflow():
    paths = list((BASE / ".github/workflows").iterdir())
    assert [p.name for p in paths] == ["windows.yml"]
    text = paths[0].read_text("utf8")
    assert "pull_request:" in text and "push:\n    branches: [main]" in text
    assert "permissions:\n  contents: read" in text and "persist-credentials: false" in text
    assert "cancel-in-progress: true" in text and "timeout-minutes:" in text
    assert "runs-on: windows-2025" in text and "locked_env.py" in text
    for term in ("pull_request_target", "self-hosted", "secrets.", "id-token", ": write",
                 "environment:", "cache:", "upload-artifact", "download-artifact"):
        assert term not in text
    actions = [x.split("uses: ")[1] for x in text.splitlines() if "uses: " in x]
    assert len(actions) == 2
    assert all(re.fullmatch(r"actions/(checkout|setup-python)@[a-f0-9]{40} # v[0-9.]+", a) for a in actions)
    assert "${{" not in text.split("run: |")[1]


def test_review_checklist():
    checklist = (BASE / "AGENTS.md").read_text("utf8")
    for term in ("SHA", "agent configuration", "test", "build scripts", "dependencies",
                 "links", "submodules", "binaries", "dotfiles", "contocon", "fast-forward"):
        assert term in checklist
    assert (BASE / ".github/pull_request_template.md").is_file()
    assert (BASE / "SECURITY.md").is_file()
