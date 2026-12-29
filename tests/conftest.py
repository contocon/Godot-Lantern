"""Harmless local launch targets, without an actual executable or user profile."""

import struct

import pytest


@pytest.fixture
def synthetic_pack(tmp_path):
    source = tmp_path / "模拟 发行包"
    source.mkdir()
    pack = source / "Meadow.pck"
    payload = b"fixture"
    header = struct.pack("<4s5I2Q", b"GDPC", 3, 4, 5, 1, 2, 112, 112 + len(payload))
    index = struct.pack("<II8sQQ16sI", 1, 8, b"test.png", 0, len(payload), bytes(16), 0)
    pack.write_bytes(header.ljust(112, b"\0") + payload + index)
    pack.with_suffix(".exe").write_bytes(b"fixture only")
    return pack
