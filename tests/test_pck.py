"""Tiny synthetic packages. None of the tests require an installed game."""

import hashlib
import struct

import pytest

from lantern.pck import scan
from lantern.service import analyze


def write(path, items, fmt=3, flags=0):
    records = bytearray(struct.pack("<I", len(items)))
    data = bytearray()
    for key, value, state in items:
        name = key.encode("utf8")
        name += bytes(-len(name) % 4)
        records += struct.pack("<I", len(name)) + name
        records += struct.pack("<QQ16sI", len(data), len(value), bytes(16), state)
        data += value
    base = 112 if fmt == 3 else 96 + len(records)
    header = struct.pack("<4s5IQ", b"GDPC", fmt, 4, 5, 1, flags, base)
    if fmt == 3:
        path.write_bytes(
            header + struct.pack("<Q", base + len(data)) + bytes(72) + data + records
        )
    else:
        path.write_bytes(header + bytes(64) + records + data)
    return path


@pytest.mark.parametrize("fmt", [2, 3])
def test_package(tmp_path, fmt):
    texture = ".godot/imported/灯 1.ctex"
    p = write(
        tmp_path / "example.pck",
        [
            ("project.godot", b'[application]\nrun/main_scene="res://main.tscn"', 0),
            (
                "main.tscn",
                '[gd_scene format=3]\n[ext_resource path="res://灯.png"]\n[ext_resource path="res://script.gd"]'.encode(),
                0,
            ),
            (
                "灯.png.import",
                f'[remap]\nuid="uid://hi"\npath.bptc="res://{texture}"\n\0'.encode(),
                0,
            ),
            (texture, b"image", 0),
            ("other.ctex", b"image", 0),
            ("script.gd.remap", b'[remap]\npath="res://script.gdc"', 0),
            ("script.gdc", b"binary", 0),
            ("a.cs", b"\0", 0),
            ("b.cs", b"\0", 0),
            ("large.bank", bytes(1024 * 1024 + 10), 0),
            (
                "missing.tres",
                b'[gd_resource]\n[ext_resource path="res://missing.wav"]',
                0,
            ),
            ("bridge.gdextension", b'[libraries]\nlinux="res://lib.so"', 0),
        ],
        fmt,
    )
    before = p.read_bytes()
    d = scan(p)
    f = d["files"]
    assert d["index_count"] == len(f) == 12 and d["package_size"] == len(before)
    assert d["pack_version"] == fmt and d["format"] == "pck"
    assert d["version"] == "4.5.1" and d["entry_known"]
    assert f[texture]["uid"] == "uid://hi"
    assert d["aliases"] == {"灯.png": texture, "script.gd": "script.gdc"}
    assert f[texture]["reachable"] and "main.tscn" in f[texture]["refs"]
    assert f["main.tscn"]["deps"] == [texture, "script.gdc"]
    assert d["missing"] == {"missing.wav": ["missing.tres"]}
    assert d["external_refs"] == {"lib.so": ["bridge.gdextension"]}
    assert not f["a.cs"]["duplicate"] and f["a.cs"]["placeholder"]
    assert f[texture]["duplicate"] == hashlib.sha256(b"image").hexdigest()
    assert analyze(d, [])["stats"]["saved"] == 5
    assert scan(p, previous=d)["reused"] == len(f)
    assert p.read_bytes() == before
    excluded = scan(p, ["*.ctex"])
    assert excluded["missing"] == d["missing"]
    assert texture not in excluded["files"]
    with pytest.raises(InterruptedError):
        scan(p, cancelled=lambda: True)


def test_uid_cache(tmp_path):
    source = b"res://one.tres"
    uid = struct.pack("<IqI", 1, 34, len(source)) + source
    p = write(
        tmp_path / "demo.pck",
        [
            (".godot/uid_cache.bin", uid, 0),
            ("one.tres", b"[gd_resource]", 0),
            ("other.tscn", b'[gd_scene]\n[ext_resource uid="uid://ba"]', 0),
            ("old.tres", b"", 2),
            ("encrypted.tres", b"opaque", 1),
        ],
    )
    d = scan(p)
    assert not d["entry_known"] and "old.tres" not in d["files"]
    assert d["files"]["other.tscn"]["deps"] == ["one.tres"]
    assert d["files"]["encrypted.tres"]["errors"] == ["Encrypted entry"]
    assert not d["files"]["encrypted.tres"]["hash"]


@pytest.mark.parametrize(
    "name,flags",
    [("../escape", 0), ("C:/test", 0), ("a", 1), ("a", 4), ("res://../test", 0)],
)
def test_reject_bad_package(tmp_path, name, flags):
    p = write(tmp_path / "bad.pck", [(name, b"x", 0)], flags=flags)
    with pytest.raises(ValueError):
        scan(p)


def test_bounds(tmp_path):
    p = write(tmp_path / "bad.pck", [("first", b"abcdef", 0)])
    original = p.read_bytes()
    for payload in (
        original[:10],
        original[:-1],
        original[:-36] + struct.pack("<Q", 10**16) + original[-28:],
    ):
        p.write_bytes(payload)
        with pytest.raises(ValueError):
            scan(p)
