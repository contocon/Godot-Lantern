import os
from pathlib import Path

import pytest

from lantern.autoload import attach, import_project

PROBE = Path(__file__).resolve().parents[1] / "probes" / "lantern_probe.gd"


@pytest.mark.parametrize(
    "header",
    [
        "",
        "[autoload]",
        '[autoload] ; test\r\nLanternProbe="*res://original.gd"\r\n[display]\r\nx=3',
    ],
)
def test_attach(tmp_path, header):
    config = tmp_path / "project.godot"
    config.write_bytes(("config_version=5\r\n" + header).encode("utf-8-sig"))
    collision = tmp_path / "lantern_probe.gd"
    collision.write_bytes(b"keep")
    filename = attach(tmp_path, PROBE)
    assert filename != "lantern_probe.gd" and collision.read_bytes() == b"keep"
    assert (tmp_path / filename).read_bytes() == PROBE.read_bytes()
    before = config.read_bytes()
    assert before.startswith(b"\xef\xbb\xbf") and before.count(b"[autoload]") == 1
    assert b"\n" not in before.replace(b"\r\n", b"")
    assert f'"*res://{filename}"'.encode() in before
    if "display" in header:
        assert before.index(filename.encode()) < before.index(b"[display]")
        assert b'LanternProbe="*res://original.gd"' in before
    assert attach(tmp_path, PROBE) == filename and config.read_bytes() == before


def test_refuse_linked_config(tmp_path):
    original = tmp_path / "original"
    original.write_bytes(b"config_version=5")
    os.link(original, tmp_path / "project.godot")
    with pytest.raises(ValueError):
        attach(tmp_path, PROBE)
    assert original.read_bytes() == b"config_version=5"


def test_import_guards(tmp_path):
    (tmp_path / "project.godot").write_bytes(b"config_version=5")
    log = tmp_path / "test.log"
    with pytest.raises(InterruptedError):
        import_project(tmp_path, "", {}, log, lambda: True)
    with pytest.raises(ValueError):
        import_project(tmp_path, "", {}, log, lambda: False)
    assert not log.exists()


@pytest.mark.parametrize("timeout", [True, False])
def test_end_import_on_cancel_or_timeout(tmp_path, monkeypatch, timeout):
    import sys

    from lantern import autoload

    (tmp_path / "project.godot").write_text("config_version=5")
    env = {
        k: str(tmp_path / k)
        for k in ("APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME", "LANTERN_TRACE_DIR")
    }

    class FakeImport:
        returncode = None

        def __init__(self, args, **kwargs):
            assert args[-1] == "--import" and "--headless" in args
            assert "LANTERN_TRACE_DIR" not in kwargs["env"]
            assert kwargs["cwd"] == tmp_path

        def __enter__(self):
            return self

        def __exit__(self, *args):
            assert self.returncode == -1

        def poll(self):
            return self.returncode

        def kill(self):
            self.returncode = -1

        def wait(self):
            assert self.returncode == -1

    monkeypatch.setattr(autoload.subprocess, "Popen", FakeImport)
    monkeypatch.setattr(autoload, "_LIMIT", 0)
    cancels = iter([False, not timeout])
    with pytest.raises(TimeoutError if timeout else InterruptedError):
        import_project(
            tmp_path,
            sys.executable,
            env,
            tmp_path / "import.log",
            lambda: next(cancels),
        )
    assert "LANTERN_TRACE_DIR" in env
