"""Offline release guard tests. No network, SDK, game or personal profile required."""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tomllib
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/locked_env.py"
spec = importlib.util.spec_from_file_location("locked_env", SCRIPT)
lock = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lock)


def test_lock_covers_release_and_dev_dependencies():
    rows = lock.load_lock()
    meta = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
    reqs = (meta["build-system"]["requires"] + meta["project"]["dependencies"]
            + meta["project"]["optional-dependencies"]["dev"])
    for req in reqs:
        project = req.split(">=")[0].split("==")[0].lower()
        assert project in rows
        if "==" in req:
            assert rows[project][0] == req.split("==")[1]
    assert {"pip", "pyinstaller-hooks-contrib", "shiboken6", "pywin32-ctypes"} <= rows.keys()
    assert all(wheel.endswith(("-any.whl", "-win_amd64.whl")) for _, _, wheel in rows.values())
    assert lock.INDEX == "https://pypi.org/simple/"
    assert {"--only-binary=:all:", "--no-deps", "--require-hashes"} <= set(lock.BINARY)
    assert {"--isolated", "--disable-pip-version-check", "--no-cache-dir"} <= set(lock.PIP)


@pytest.mark.parametrize("suffix", [
    "--extra-index-url https://example.invalid/", "-r other.txt", "foo==1", "pkg @ file:///test",
])
def test_lock_refuses_options_and_unhashed_lines(tmp_path, suffix):
    fixture = tmp_path / "test.lock"
    fixture.write_text(lock.LOCK.read_text("ascii") + "\n" + suffix, encoding="ascii")
    with pytest.raises(ValueError, match="syntax"):
        lock.load_lock(fixture)


def test_wheel_inventory_rejects_corruption_extras_and_missing(tmp_path):
    payload = b"not executable"
    item = tmp_path / "fixture-1-py3-none-any.whl"
    rows = {"fixture": ("1", hashlib.sha256(payload).hexdigest(), item.name)}
    with pytest.raises(ValueError, match="Missing"):
        lock.verify_wheels(tmp_path, rows)
    item.write_bytes(payload)
    lock.verify_wheels(tmp_path, rows)
    item.write_bytes(payload + b"!")
    with pytest.raises(ValueError, match="digest mismatch"):
        lock.verify_wheels(tmp_path, rows)
    item.write_bytes(payload)
    other = tmp_path / ".extra"
    other.write_text("keep")
    with pytest.raises(ValueError, match="unexpected"):
        lock.verify_wheels(tmp_path, rows)
    assert item.read_bytes() == payload and other.read_text() == "keep"


def test_wheel_inventory_rejects_reparse_ancestor(tmp_path, monkeypatch):
    read_info = Path.lstat
    fake = SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
    monkeypatch.setattr(Path, "lstat", lambda path: fake if path == tmp_path else read_info(path))
    with pytest.raises(ValueError, match="reparse"):
        lock.safe_path(tmp_path / "child", missing=True)


@pytest.mark.parametrize("key", ["PIP_EXTRA_INDEX_URL", "PIP_FIND_LINKS", "PIP_TRUSTED_HOST"])
def test_release_rejects_pip_overrides(tmp_path, monkeypatch, key):
    monkeypatch.setenv(key, "example.invalid")
    with pytest.raises(ValueError, match="overrides"):
        lock.clean_env(tmp_path)


def test_release_isolates_user_config_and_cache(tmp_path, monkeypatch):
    for key in list(os.environ):
        if key.upper().startswith("PIP_"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("SystemRoot", str(tmp_path / "Windows"))
    for name in ("PYTHONPATH", "PIP_CONFIG_FILE", "PIP_CACHE_DIR", "HTTP_PROXY", "DUMMY_API_KEY"):
        monkeypatch.setenv(name, "fixture-marker")
    env = lock.clean_env(tmp_path)
    assert env["PIP_CONFIG_FILE"] == os.devnull
    assert env["USERPROFILE"] == env["TEMP"] == str(tmp_path)
    assert "fixture-marker" not in env.values()


def test_cli_refuses_skip_install_before_creating_destination(tmp_path):
    dst = tmp_path / "new"
    result = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), "--dest", str(dst), "--skip-install"],
        cwd=tmp_path, capture_output=True, timeout=20, check=False,
    )
    assert result.returncode == 2 and b"--skip-install" in result.stderr
    assert not dst.exists()


def test_probe_only_uses_local_references():
    root = ROOT / "probes/sts2"
    nuget = ET.parse(root / "NuGet.Config")
    for section in ("packageSources", "fallbackPackageFolders", "auditSources"):
        assert [e.tag for e in nuget.find(section)] == ["clear"]
    config = json.loads((root / "global.json").read_text("utf-8"))
    assert config["sdk"] == {"version": "9.0.100", "rollForward": "latestFeature", "allowPrerelease": False}
    project = ET.parse(root / "LanternProbe.csproj")
    assert project.findtext(".//TargetFramework") == "net9.0"
    assert not project.findall(".//PackageReference")
    assert {r.get("Include") for r in project.findall(".//Compile")} == {"Measure.cs"}
    refs = project.findall(".//Reference")
    assert {r.get("Include") for r in refs} == {"GodotSharp", "sts2"}
    for ref in refs:
        assert ref.get("HintPath") == f"$(LanternGameData)/{ref.get('Include')}.dll"
        assert ref.get("Private") == "false"
