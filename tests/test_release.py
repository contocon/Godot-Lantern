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
        """Godot Engine v4.5.1.stable.official.f62fdbde1
Loading resource: res://a.png
Loading resource: res://a.ctex
Resource still in use: res://a.png::Sub_1 (Image)
Resource still in use: res://a.png (ImageTexture)
Loading resource: res://b.png
Loading resource: res://c.png
Failed loading resource: res://c.png
Resource still in use: res://c.png (ImageTexture)
Loading resource: res://unmapped/something.tres
Loading resource: res://../private.cfg
""",
        encoding="utf-8",
    )
    run = dict(parse_log(log, s), id=9)
    assert not any("Header missing" in warning for warning in run["warnings"])
    assert run["resident"] == run["seen"] == ["a.ctex"]
    assert run["completed"] == []
    assert run["unmatched"] == ["unmapped/something.tres"]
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
    from lantern.core import _signature

    s = {"format": "pck", "package_size": 0, "_cache": {"package_signature": _signature(pack.stat())}}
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


def test_upgrade_retirement_allowlist():
    """Pin the six names and content hashes from the published 0.4.2 ZIP."""
    import hashlib
    import re

    root = Path(__file__).resolve().parents[1]
    setup = (root / "installer/setup.iss").read_text("utf8")
    pins = re.findall(r"LegacyFile\(Dir \+ '([^']+)', '([a-f0-9]{64})', Commit\)", setup)
    assert len(pins) == 6
    manifest = "".join(f"{name} {digest}\n" for name, digest in sorted(pins))
    assert hashlib.sha256(manifest.encode()).hexdigest() == (
        "ada51717286f1f7c549761f522a531157dbc5fb278bd4755472558ab2b82c20f"
    )
    assert "958846a99e580556b023dad4d1e472ea81725d17a14737c4c4af538c620d9823" in setup
    distributed = (root / "installer/release-files.txt").read_text("utf8").splitlines()
    assert sorted(n for n in distributed if n.startswith("probes/")) == [
        "probes/README.md", "probes/lantern_probe.gd"
    ]


def test_upgrade_cleanup_is_post_success_and_handle_bound():
    setup = (Path(__file__).resolve().parents[1] / "installer/setup.iss").read_text("utf8")
    for unsafe in ("[installdelete]", "[uninstalldelete]", "deltree(", "deletefile("):
        assert unsafe not in setup.lower()
    body = setup.split("function LegacyFile(", 1)[1].split("function LegacyFiles(", 1)[0]
    checks = ["HasLink(Path)", "OpenExclusive(Path", "Info.LinkCount <> 1",
              "THandleStream.Create(H)", "GetSHA256OfString(Content)",
              "if Commit then", "MarkForDeletion(H", "ReleaseHandle(H)"]
    positions = [body.index(check) for check in checks]
    assert positions == sorted(positions)
    assert setup.count("LegacyFiles(AddBackslash(LegacyDir), True)") == 1
    success = setup.split("procedure CurStepChanged", 1)[1].split("function ValidateTarget", 1)[0]
    assert success.index("CurStep <> ssDone") < success.index("InstalledHere(Path)")
    assert success.index("LegacyFiles(AddBackslash(LegacyDir), False)") < success.index(
        "LegacyFiles(AddBackslash(LegacyDir), True)"
    )
    assert "LegacyDir := '';" in setup and "if not CheckLegacy(Path, Exe) then Exit;" in setup


def test_upgrade_writes_executable_last_and_keeps_marker():
    setup = (Path(__file__).resolve().parents[1] / "installer/setup.iss").read_text("utf8")
    files = setup.split("[Files]", 1)[1].split("[Icons]", 1)[0]
    sources = [line for line in files.splitlines() if line.startswith("Source:")]
    assert len(sources) == 3
    assert r'Excludes: "\Godot-Lantern.exe"' in sources[0]
    assert 'Source: "installation.id"' in sources[1] and "onlyifdoesntexist" in sources[1]
    assert sources[2].startswith(r'Source: "{#Payload}\Godot-Lantern.exe";')
