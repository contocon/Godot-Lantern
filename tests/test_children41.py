"""Synthetic processes only. No game, editor or external service required."""

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from lantern import autoload, children, enhanced, play


def test_environment_allowlist(tmp_path, monkeypatch):
    markers = (
        "DUMMY_API_KEY",
        "GITHUB_TOKEN",
        "HTTPS_PROXY",
        "PRIVATE_OPTION",
        "PYTHONPATH",
        "LANTERN_TRACE_DIR",
        "NUGET_AUTH_TOKEN",
    )
    for key in markers:
        monkeypatch.setenv(key, "fixture")
    ordinary = children.safe_env()
    assert "PATH" in ordinary
    assert not set(markers).intersection(ordinary)
    root = tmp_path / "demo"
    root.mkdir()
    (root / "project.godot").write_text("config_version=5")
    capture, env = enhanced.prepare(
        tmp_path, root, {"files": {}, "aliases": {}}, [], lambda: False
    )
    assert env["LANTERN_TRACE_DIR"] == str(capture)
    assert all(env.get(key) != "fixture" for key in markers)
    assert Path(env["HOME"]).is_relative_to(tmp_path)
    env["UNEXPECTED"] = "not inherited"
    calls = []

    class FakeTool:
        returncode = 0

        def __init__(self, args, **kwargs):
            supplied = kwargs["env"]
            assert not (set(markers) | {"UNEXPECTED"}).intersection(supplied)
            assert supplied["APPDATA"] == env["APPDATA"]
            if "build" in args:
                assert supplied["LanternGameData"] == str(root / play.DATA)
                out = (
                    Path(args[args.index("--artifacts-path") + 1])
                    / "bin/LanternProbe/release"
                )
                out.mkdir(parents=True)
                (out / "LanternProbe.dll").touch()
                calls.append("build")
            else:
                assert "--import" in args
                calls.append("import")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def poll(self):
            return 0

        def wait(self, timeout=None):
            return 0

    probes = tmp_path / "probes"
    (probes / "sts2").mkdir(parents=True)
    (probes / "sts2/LanternProbe.json").write_text("{}")
    monkeypatch.setattr(play, "PROBES", probes)
    monkeypatch.setattr(play.shutil, "which", lambda _: sys.executable)
    monkeypatch.setattr(subprocess, "Popen", FakeTool)
    autoload.import_project(
        root, sys.executable, env, capture / "import.log", lambda: False
    )
    play._install(root, env, capture / "build.log", lambda: False)
    assert calls == ["import", "build"]


@pytest.mark.skipif(os.name != "nt", reason="Windows job lifecycle")
@pytest.mark.parametrize("cancel", [False, True])
def test_private_job_reaps_helper(tmp_path, cancel):
    import psutil

    pid_file = tmp_path / "helper.pid"
    code = """
import subprocess,sys,time
from pathlib import Path
p=subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"])
Path(sys.argv[1]).write_text(str(p.pid))
time.sleep(float(sys.argv[2]))
"""
    with subprocess.Popen(
        [sys.executable, "-c", code, str(pid_file), "20" if cancel else "0"],
        env=children.safe_env(),
        creationflags=children.launch_flags(),
        cwd=tmp_path,
    ) as proc:
        assert not pid_file.exists()
        with children.managed(proc, suspended=True):
            deadline = time.monotonic() + 10
            while not pid_file.exists() or not pid_file.stat().st_size:
                if time.monotonic() > deadline:
                    pytest.fail("Helper did not start")
                time.sleep(0.05)
            helper = psutil.Process(int(pid_file.read_text()))
            assert helper.is_running()
            if cancel:
                proc.terminate()
            proc.wait(timeout=8)
        assert not helper.is_running()
        if not cancel:
            assert proc._lantern_forced


@pytest.mark.skipif(os.name != "nt", reason="Windows job lifecycle")
def test_attachment_error_reaps_suspended_process(tmp_path, monkeypatch):
    def refuse(*args):
        raise OSError("job unavailable")

    monkeypatch.setattr(children, "_attach", refuse)
    marker = tmp_path / "started"
    with (
        pytest.raises(OSError, match="job unavailable"),
        subprocess.Popen(
            [sys.executable, "-c", "open('started', 'w').close()"],
            env=children.safe_env(),
            creationflags=children.launch_flags(),
            cwd=tmp_path,
        ) as proc,
        children.managed(proc, suspended=True),
    ):
        pytest.fail("Unexpected launch")
    assert not marker.exists()
    assert proc.poll() is not None
