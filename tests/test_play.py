import json
from pathlib import Path

import pytest

from lantern import launch, play, service


def test_automatic_without_manual_probe(tmp_path, monkeypatch):
    monkeypatch.setenv("LANTERN_HOME", str(tmp_path / "data"))
    root = tmp_path / "工程 demo"
    root.mkdir()
    config = root / "project.godot"
    config.write_text('[application]\nconfig/name="Test"\n')
    (root / "icon.svg").write_text("<svg/>")
    (root / "idle.svg").write_text("<svg/>")
    before = config.read_bytes()
    exe = tmp_path / "Godot.exe"
    exe.touch()
    store = service.Store()
    snapshot = store.scan(root, [], lambda *_: None, lambda: False)

    def check(folder, engine, env, log, cancel):
        assert (folder / "lantern_probe.gd").is_file()
        assert "[autoload]" in (folder / "project.godot").read_text()
        assert folder.is_relative_to(store.home)
        assert Path(env["APPDATA"]).is_relative_to(store.home)

    monkeypatch.setattr(play, "import_project", check)

    class Child:
        def __init__(self, args, **kwargs):
            assert Path(args[2]) == kwargs["cwd"]
            Path(args[-1]).write_text(
                "Godot Engine v4.7\nLoading resource: res://icon.svg\n"
            )
            (Path(kwargs["env"]["LANTERN_TRACE_DIR"]) / "cache.tsv").write_text(
                "1\tres://icon.svg\n1\t#\t9\t0\n"
            )

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def poll(self):
            return 0

        def wait(self):
            return 0

    monkeypatch.setattr(service.subprocess, "Popen", Child)
    for added in (1, 0):
        run = store.trace(
            root,
            snapshot,
            "demo",
            exe,
            None,
            lambda: False,
            automatic=True,
            approval=launch.review(store.home, root, snapshot, exe, automatic=True),
        )
        assert run["added"] == added and run["method"] == "godot"
    result = service.analyze(snapshot, store.runs(root))
    assert result["files"]["idle.svg"]["review_reason"] == "unreachable"
    assert not result["files"]["icon.svg"]["review_reason"]
    assert config.read_bytes() == before and not (root / "lantern_probe.gd").exists()
    assert not list(store.home.glob("tmp*/play"))


def test_pack_auto_detection_and_private_copy(tmp_path):
    src = tmp_path / "input"
    src.mkdir()
    pack = src / "SlayTheSpire2.pck"
    pack.touch()
    pack.with_suffix(".exe").touch()
    (src / play.DATA).mkdir()
    for name in ("sts2.dll", "GodotSharp.dll"):
        (src / play.DATA / name).touch()
    for name in ("SAVE", "mods", "Sentry"):
        (src / name).mkdir()
        (src / name / "private").touch()
    assert play.auto_kind(pack) == ""
    (src / "release_info.json").write_text(json.dumps({"version": "v0.113.0"}))
    assert play.auto_kind(pack) == "sts2"
    dest = tmp_path / "out"
    play._copy(src, dest, True, lambda: False, lambda *_: None)
    assert (dest / pack.name).exists() and not list(dest.rglob("private"))
    with pytest.raises(ValueError):
        play._copy(src, src / "nested", False, lambda: False, lambda *_: None)
    with pytest.raises(InterruptedError):
        play._copy(src, tmp_path / "cancel", True, lambda: True, lambda *_: None)
