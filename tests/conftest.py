"""Harmless local launch targets, without a game, SDK, plugin or user profile."""

import struct

import pytest

from lantern import launch, play


@pytest.fixture
def synthetic_sts(tmp_path, monkeypatch):
    source = tmp_path / "模拟 发行包"
    source.mkdir()
    pack = source / "SlayTheSpire2.pck"
    payload = b"fixture"
    header = struct.pack("<4s5I2Q", b"GDPC", 3, 4, 5, 1, 2, 112, 112 + len(payload))
    index = struct.pack("<II8sQQ16sI", 1, 8, b"test.png", 0, len(payload), bytes(16), 0)
    pack.write_bytes(header.ljust(112, b"\0") + payload + index)
    pack.with_suffix(".exe").write_bytes(b"fixture only")
    (source / "release_info.json").write_text('{"version":"v0.113.0"}')
    libs = source / play.DATA
    libs.mkdir()
    for name in ("sts2.dll", "GodotSharp.dll"):
        (libs / name).write_bytes(b"fixture only")
    host = tmp_path / "dotnet.exe"
    host.write_bytes(b"fixture only")
    monkeypatch.setattr(launch, "compiler", lambda: host)
    return pack
