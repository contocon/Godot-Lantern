import hashlib
import json
from pathlib import Path

import pytest

from lantern.core import MAX_LINE, _cycles, diff, scan


def put(root, key, data):
    path = root / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode())


@pytest.fixture
def project(tmp_path):
    put(
        tmp_path,
        "project.godot",
        """config_version=5
[application]
config/name="测试 灯 +β"
config/features=PackedStringArray("4.7", "GL Compatibility")
run/main_scene="uid://abc"
[autoload]
World="*res://global.gd"
""",
    )
    put(
        tmp_path,
        "main.tscn",
        """[gd_scene format=3 uid="uid://abc"]
[ext_resource type="Script" uid="uid://bdc" path="res://outdated.gd" id="1"]
[node name="Example" type="Node"]""",
    )
    put(tmp_path, "global.gd", "extends Node\n")
    put(tmp_path, "scripts/main.gd.uid", "uid://bdc\n")
    put(
        tmp_path,
        "scripts/main.gd",
        """extends Node
var effect = preload("../shader.gdshader")
var color = load("uid://xyz")
var actor = Character.new()
# var commented = preload("res://unused.wav")
var path = "res://sounds/" + symbol + ".wav"
""",
    )
    put(tmp_path, "character.gd", "class_name Character\nextends Node\n")
    put(tmp_path, "shader.gdshader", '#include "res://light.gdshaderinc"')
    put(tmp_path, "light.gdshaderinc", "const float PI_2 = 1.5708;")
    put(tmp_path, "色 彩 +β.svg", '<svg width="15" />')
    put(
        tmp_path,
        "色 彩 +β.svg.import",
        """[remap]
uid="uid://xyz"
path="res://.godot/imported/file.ctex"
[deps]
dest_files=["res://.godot/imported/file.ctex", "res://.godot/imported/file.s3tc.ctex"]""",
    )
    put(tmp_path, ".godot/imported/file.ctex", b"test")
    put(tmp_path, "unused.wav", b"sound")
    return tmp_path


def test_graph_metadata_and_read_only(project):
    before = {p: p.stat().st_mtime_ns for p in project.rglob("*")}
    snap = scan(project)
    assert snap["name"] == "测试 灯 +β"
    assert snap["version"] == "4.7"
    assert not snap["missing"]
    assert snap["cache_size"] == 4
    assert snap["aliases"] == {
        ".godot/imported/file.ctex": "色 彩 +β.svg",
        ".godot/imported/file.s3tc.ctex": "色 彩 +β.svg",
    }
    files = snap["files"]
    assert not any(key.endswith((".uid", ".import")) for key in files)
    assert files["main.tscn"]["deps"] == ["scripts/main.gd"]
    assert "UID overrides stale path" in files["main.tscn"]["errors"]
    assert files["scripts/main.gd"]["deps"] == [
        "character.gd",
        "shader.gdshader",
        "色 彩 +β.svg",
    ]
    assert files["色 彩 +β.svg"]["refs"] == ["scripts/main.gd"]
    assert files["light.gdshaderinc"]["reachable"]
    assert files["global.gd"]["reachable"]
    assert not files["unused.wav"]["reachable"]
    assert not files["unused.wav"]["refs"]
    assert before == {p: p.stat().st_mtime_ns for p in project.rglob("*")}
    assert str(project) not in json.dumps(snap)


def test_static_heuristics(project):
    put(project, "data.json", '{"refs": ["res:\\/\\/unused.wav", "res://MISSING.mp3"]}')
    put(project, "data.csv", 'index,name\n1,"res://unused.wav"\n')
    put(project, "audio.cfg", "[audio]\npath=res://unused.wav")
    put(
        project,
        "app.cs",
        """// "res://ignored.png"
/* var missing = "res://missing.gif";
*/
var a = GD.Load<AudioStream>("res://UNUSED.WAV");
""",
    )
    put(
        project,
        "model.gltf",
        '{"images":[{"uri":"%E8%89%B2%20%E5%BD%A9%20+%CE%B2.svg"}]}',
    )
    put(
        project,
        "data.gd",
        "var p = load('user://settings.cfg')\nvar k=load('res://../sensitive.cfg')\n",
    )
    actual = scan(project)
    assert actual["missing"] == {"MISSING.mp3": ["data.json"]}
    files = actual["files"]
    assert files["unused.wav"]["refs"] == [
        "app.cs",
        "audio.cfg",
        "data.csv",
        "data.json",
    ]
    assert files["model.gltf"]["deps"] == ["色 彩 +β.svg"]
    assert "Path case mismatch" in files["app.cs"]["errors"]
    assert "sensitive" not in json.dumps(actual)


def test_unsupported_and_invalid_files(project):
    for key in [
        "binary.scn",
        "scene.res",
        "model.glb",
        "bad.gd",
        "bad.tscn",
        "bad.json",
    ]:
        put(project, key, b"\xf0\xff\x00")
    put(project, "oversize.gd", b" " * MAX_LINE + b'\nload("res://unused.wav")')
    snap = scan(project)
    for key in [
        "binary.scn",
        "scene.res",
        "model.glb",
        "bad.gd",
        "bad.tscn",
        "bad.json",
        "oversize.gd",
    ]:
        assert snap["files"][key]["errors"]
        assert (
            snap["files"][key]["hash"]
            == hashlib.sha256((project / key).read_bytes()).hexdigest()
        )
    assert snap["files"]["oversize.gd"]["deps"] == ["unused.wav"]


def test_incremental_and_diff(project):
    put(project, "removed.gd", "var x=1")
    old = scan(project)
    original = json.dumps(old)
    copied = json.loads(original)
    assert scan(project, previous=copied)["reused"] == len(old["files"])
    (project / "removed.gd").unlink()
    put(project, "scripts/main.gd.uid", "uid://abc1234")
    put(project, "new.wav", b"sound")
    put(project, "global.gd", 'var a=load("res://notfound.wav")')
    put(project, "another.wav", b"other")
    snap = scan(project, previous=copied)
    assert copied == old
    assert snap["reused"] == len(snap["files"]) - 4
    assert snap["files"]["scripts/main.gd"]["uid"] == "uid://abc1234"
    assert not snap["files"]["scripts/main.gd"]["reachable"]
    assert snap["files"]["new.wav"]["duplicate"]
    assert not snap["files"]["another.wav"]["duplicate"]
    changes = diff(old, snap)
    assert changes["added"] == ["another.wav", "new.wav"]
    assert changes["removed"] == ["removed.gd"]
    assert changes["changed"] == ["global.gd"]
    assert changes["size_delta"] == 10 - 7 + len(
        'var a=load("res://notfound.wav")'
    ) - len("extends Node\n")
    assert changes["counts_delta"]["Script"] == -1
    assert changes["counts_delta"]["Audio"] == 2
    assert changes["new_missing"] == {
        "notfound.wav": ["global.gd"],
        "outdated.gd": ["main.tscn"],
    }
    assert changes["new_duplicates"] == [["new.wav", "unused.wav"]]
    assert not diff(snap, snap)["new_duplicates"]


def test_runtime_load_uses_project_root_and_preload_uses_script_directory(tmp_path):
    put(tmp_path, "project.godot", "[application]\n")
    put(
        tmp_path,
        "sub/test.gd",
        """extends "base.gd"
var a = load("direct.tres")
var b = ResourceLoader.load('explicit.tres')
const C = preload("pre.tres")
const D = preload("res://absolute.tres")
""",
    )
    for folder in ("", "sub/"):
        put(tmp_path, folder + "base.gd", "extends Node")
        for name in ("direct", "explicit", "pre", "absolute"):
            put(tmp_path, folder + name + ".tres", '[gd_resource type="Resource"]')
    expected = [
        "absolute.tres", "direct.tres", "explicit.tres", "sub/base.gd", "sub/pre.tres"
    ]
    first = scan(tmp_path)
    assert first["files"]["sub/test.gd"]["deps"] == expected
    old = first["files"]["sub/test.gd"]["_cache"]
    old["signature"][0] = 4
    old["paths"] = [["sub/direct.tres", ""]]
    refreshed = scan(tmp_path, previous=first)
    assert refreshed["files"]["sub/test.gd"]["deps"] == expected
    assert refreshed["reused"] == len(first["files"]) - 1
    assert scan(tmp_path, previous=refreshed)["reused"] == len(first["files"])


def test_class_and_uid_conflicts(project):
    old = scan(project)
    put(project, "third.gd", "class_name Character\n")
    put(project, "third.gd.uid", "uid://bdc")
    snap = scan(project, previous=old)
    assert "Ambiguous global class" in snap["files"]["scripts/main.gd"]["errors"]
    assert "Ambiguous UID" in snap["files"]["main.tscn"]["errors"]
    assert "Duplicate UID" in snap["files"]["third.gd"]["errors"]
    assert "character.gd" not in snap["files"]["scripts/main.gd"]["deps"]


def test_ignore_and_cancel(project):
    for key in [
        ".git/asset.gd",
        ".venv/test.gd",
        "build/main.tscn",
        "test/dev/test.gd",
        "other.bak",
        "Scenes/a.gd",
    ]:
        put(project, key, "ignored")
    put(project, "global.gd", 'var x=load("res://Scenes/a.gd")')
    calls = []
    actual = scan(
        project,
        ["TEST/dev", "*.bak", "scenes/*"],
        progress=lambda n, m: calls.append((n, m)),
    )
    assert not actual["missing"]
    assert "Excluded or unreadable dependency" in actual["files"]["global.gd"]["errors"]
    assert not any(row["size"] == 7 for row in actual["files"].values())
    assert calls[0][0] == 0
    assert calls[-1][0] == calls[-1][1] == len(actual["files"])
    with pytest.raises(InterruptedError):
        scan(project, cancelled=lambda: True)
    calls.clear()
    with pytest.raises(InterruptedError):
        scan(
            project,
            progress=lambda n, m: calls.append(n),
            cancelled=lambda: bool(calls),
        )


def test_permission_failure(project, monkeypatch):
    original = Path.open

    def blocked(self, *args, **kwargs):
        if self.name == "unused.wav":
            raise PermissionError("Sensitive path")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", blocked)
    actual = scan(project)
    assert actual["files"]["unused.wav"]["errors"] == ["Read failed"]
    assert "Sensitive path" not in json.dumps(actual)


def test_deep_cycles():
    files = {n: {"refs": [], "deps": [], "cycle": False} for n in range(5001)}
    for source, target in [(i, i + 1) for i in range(4999)] + [
        (4999, 49),
        (5000, 5000),
    ]:
        files[source]["deps"].append(target)
        files[target]["refs"].append(source)
    _cycles(files, lambda: False)
    assert all(row["cycle"] == (n >= 49) for n, row in files.items())


def test_example():
    demo = Path(__file__).resolve().parents[1] / "examples" / "beacon"
    result = scan(demo)
    files = result["files"]
    assert not result["missing"]
    assert files["silent.wav"]["refs"] == ["settings.cfg"]
    assert files["identity.tres"]["refs"] == ["main.gd"]
    assert files["optional.tres"]["reachable"]
    assert files["hidden.tres"]["duplicate"] == files["copy.tres"]["duplicate"] != ""
    assert not files["灯 标 +01.svg"]["refs"]
    assert not files["orphan.tres"]["refs"]


def test_metadata_case_and_json_escapes(project):
    put(project, "Case.gd", "extends Node")
    put(project, "case.GD.uid", "uid://cde")
    put(project, "refs.json", r'["res://\u8272 \u5f69 +\u03b2.svg","uid://cde"]')
    put(project, "invalid.json", '{"asset":"res://unused.wav"')
    rows = scan(project)["files"]
    assert rows["refs.json"]["deps"] == ["Case.gd", "色 彩 +β.svg"]
    assert not rows["refs.json"]["errors"]
    assert rows["invalid.json"]["errors"]
    assert rows["invalid.json"]["deps"] == ["unused.wav"]


def test_extended_paths(project):
    from lantern.core import _native

    key = "深层目录测试/" * 45 + "asset.gd"
    put(_native(project), key, "extends Node")
    assert scan(project)["files"][key]["hash"]


def test_link_loop(project):
    link = project / "loop"
    try:
        link.symlink_to(project, target_is_directory=True)
    except OSError:
        # Creating a symlink may need privileges on Windows. Use the same
        # junction primitive as CPython's test suite if available.
        api = pytest.importorskip("_winapi")
        api.CreateJunction(str(project), str(link))
    result = scan(project)
    assert "Link skipped: loop" in result["warnings"]
    assert not any(path.startswith("loop/") for path in result["files"])


def test_dynamic_candidates_use_exact_inventory_and_source_line(tmp_path):
    put(tmp_path, "project.godot", "[application]\n")
    put(tmp_path, "music/a.ogg", b"a")
    put(tmp_path, "music/C.ogg", b"C")
    put(tmp_path, "music/other.ogg", b"other")
    put(tmp_path, "main.gd", 'const FILES = ["a", "b", "c"]\nfunc fetch(i):\n'
        '    return load("res://music/" + FILES[i] + ".ogg")\n')
    s = scan(tmp_path)
    a = s["files"]["music/a.ogg"]
    assert a["potential"] == [["main.gd", 3]]
    assert not a["refs"] and not a["reachable"] and not s["missing"]
    assert not s["files"]["main.gd"]["deps"]
    assert any("line 3" in msg for msg in s["files"]["main.gd"]["errors"])
    assert not any(s["files"][f"music/{x}.ogg"].get("potential") for x in ("C", "other"))
    put(tmp_path, "music/b.ogg", b"b")
    again = scan(tmp_path, previous=json.loads(json.dumps(s)))
    assert again["files"]["music/b.ogg"]["potential"] == [["main.gd", 3]]
    assert again["files"]["music/a.ogg"]["potential"] == a["potential"]
    put(tmp_path, "main.gd", "func fetch(i): return load(get_path(i))\n")
    last = scan(tmp_path, previous=again)
    assert not any(row.get("potential") for row in last["files"].values())
    assert any("line 1" in msg for msg in last["files"]["main.gd"]["errors"])
