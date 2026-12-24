from pathlib import Path

import pytest

from lantern.service import analyze, launch_args, parse_log


def test_release_log(tmp_path):
    def entry():
        return {
            "size": 42,
            "refs": [],
            "uid": "",
            "duplicate": "",
            "errors": [],
            "kind": "Image",
        }

    s = {
        "files": {k: entry() for k in ["a.ctex", "b.png", "c.png"]},
        "aliases": {"a.png": "a.ctex"},
    }
    log = tmp_path / "game.log"
    log.write_text(
        """MegaDot v4.5.1.m.14.mono.custom_build
Loading resource: res://a.png
Loading resource: res://a.ctex
Resource still in use: res://a.png::Sub_1 (Image)
Resource still in use: res://a.png (ImageTexture)
Loading resource: res://b.png
Loading resource: res://c.png
Failed loading resource: res://c.png
Resource still in use: res://c.png (ImageTexture)
Loading resource: res://atlas.sprites/something.tres
Loading resource: res://../private.cfg
""",
        encoding="utf-8",
    )
    run = dict(parse_log(log, s), id=9)
    assert run["resident"] == run["seen"] == ["a.ctex"]
    assert run["completed"] == []
    assert run["unmatched"] == ["atlas.sprites/something.tres"]
    assert run["unmapped_events"] == 2
    assert run["failed"] == ["c.png"]
    d = analyze(s, [run])
    assert (
        d["stats"]["observed"] == d["stats"]["attempted"] == d["stats"]["failed"] == 1
    )
    assert d["files"]["b.png"]["attempts"] == [9]
    assert d["files"]["a.ctex"]["resident"] == [9]
    assert "failed" in d["files"]["c.png"]["tags"]


def test_game_launch_target(tmp_path):
    pack = tmp_path / "game box.pck"
    exe = pack.with_suffix(".exe")
    other = tmp_path / "other.exe"
    for path in [pack, exe, other]:
        path.touch()
    s = {"format": "pck", "package_size": 0}
    path = Path("output.log")
    assert launch_args(pack, s, exe, path) == [
        str(exe),
        "--verbose",
        "--log-file",
        str(path),
    ]
    with pytest.raises(ValueError):
        launch_args(pack, s, other, path)
    pack.write_bytes(b"new")
    with pytest.raises(ValueError):
        launch_args(pack, s, exe, path)
