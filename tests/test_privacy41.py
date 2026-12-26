import csv
import json

import pytest

from lantern.reports import cell, clean, export
from lantern.service import Store, analyze


@pytest.mark.parametrize(
    "raw",
    [
        r"Note D:\work folder\hidden\project",
        r"Note \\hidden\team\project",
        "Note: /home/hidden/project",
        "Note /Users/hidden/My Files/project",
        "Note //hidden/team/project",
        "file:///tmp/hidden/notes",
        "Note /private/hidden",
        "Note ~/hidden/logs",
        "One /home/hidden\nTwo /Users/hidden",
        "User: hidden+test@" + "example.invalid",
        "https://hidden:example" + "@example.invalid/logs",
        "Authorization: Bearer hidden-token",
        "Bearer hidden-test",
        "APP_API_KEY=hidden",
        '"access_token": "hidden"',
        "password = hidden",
        "sk-" + "hidden" * 5,
        "ghp_" + "hidden" * 6,
        "AIza" + "hidden" * 6,
        "AKIA" + "hidden" + "A" * 10,
    ],
)
def test_redacted(raw):
    assert "hidden" not in clean(raw)


def test_preserve_references():
    safe = [
        "res://ui/scene.tscn",
        "user://save",
        "uid://abcd",
        "ui/1/home/demo",
        "ui/Users/menu.svg",
        "https://example.invalid/demo",
        "local-icon.svg",
    ]
    assert clean(safe) == safe
    names = ["images/first@" + "example.invalid", "images/second@" + "example.invalid"]
    data = clean(
        {"files": {key: {} for key in names}, "refs": names, "nested": tuple(names)}
    )
    assert len(data["files"]) == 2
    assert list(data["files"]) == data["refs"] == data["nested"]
    assert "@" not in str(data)


@pytest.mark.parametrize(
    "raw", ["+demo", " =demo", "\t@demo", "\ufeff=demo", "\u200b-demo"]
)
def test_csv(raw):
    assert cell(raw) == "'" + raw


@pytest.mark.parametrize("ext", ["json", "html", "csv"])
def test_anonymous_export(tmp_path, monkeypatch, ext):
    monkeypatch.setenv("LANTERN_HOME", str(tmp_path / "db"))
    root = tmp_path / "demo"
    root.mkdir()
    (root / "project.godot").write_text('[application]\nconfig/name="ProjectName"\n')
    snapshot = Store().scan(root, [], lambda *_: None, lambda: False)
    snapshot["name"] = "ProjectName"
    snapshot["missing"] = {
        "=demo.svg": ["Note /home/hidden"],
        "lost.svg": ["token=hidden"],
    }
    run = {
        "id": 2,
        "name": "RunName",
        "start": "now",
        "end": "now",
        "warnings": ["Note //hidden/logs"],
        "seen": [],
        "valid": False,
        "capture": "HiddenCapture",
    }
    data = analyze(snapshot, [run])
    dst = tmp_path / ("out." + ext)
    export(data, dst, anonymous=True)
    content = dst.read_text(encoding="utf-8-sig")
    assert "ProjectName" not in content and "RunName" not in content
    assert "hidden" not in content.lower()
    assert "project.godot" in content
    assert data["name"] == "ProjectName" and run["name"] == "RunName"
    assert run["capture"] == "HiddenCapture"
    if ext == "csv":
        rows = list(csv.DictReader(content.splitlines()))
        assert any(r["path"] == "'=demo.svg" for r in rows)
        assert all(None not in r and None not in r.values() for r in rows)
    else:
        assert "Run #2" in content
        if ext == "json":
            assert json.loads(content)["name"] == "Project"
        export(data, dst, overwrite=True)
        standard = dst.read_text(encoding="utf8")
        assert "RunName" in standard and "ProjectName" in standard
        assert "/home/hidden" not in standard and "//hidden" not in standard
