from pathlib import Path
import hashlib
import subprocess
import sys
import zipfile

import pytest


ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / "scripts"))
import package_release as release
import release_checks as checks


def test_reject_wrong_head_dirty_and_skip(monkeypatch):
    sha = "a" * 40
    monkeypatch.setattr(release, "git", lambda *a: sha.encode() if a[0] == "rev-parse" else b" M file")
    with pytest.raises(ValueError):
        release.check_head("b" * 40)
    with pytest.raises(ValueError):
        release.check_head(sha)
    args = [sys.executable, "-I", "-S", str(ROOT / "scripts/package_release.py"), "--reviewed", sha]
    for arg in ("-SkipInstall", "--skip-install", "--extra-files"):
        p = subprocess.run([*args, arg], capture_output=True)
        assert p.returncode == 2 and b"unrecognized arguments" in p.stderr


def test_zip_mutation_and_extra(tmp_path):
    folder = tmp_path / "app"
    folder.mkdir()
    doc = folder / "license.txt"
    doc.write_bytes(b"approved")
    original = checks.hashes(folder)
    good = tmp_path / "good.zip"
    expected = checks.archive(folder, good, original)
    fingerprint = checks.digest(good)
    for names in (["app/extra.db"], ["app/../file"], ["app/license.txt"], ["App/license.txt", "app/license.txt"]):
        with zipfile.ZipFile(tmp_path / "changed.zip", "w") as z:
            for n in names:
                z.writestr(n, b"modified")
        with pytest.raises(ValueError):
            checks.verify_archive(tmp_path / "changed.zip", expected)
    extra = folder / "unexpected.dll"
    extra.write_bytes(b"fixture")
    with pytest.raises(ValueError):
        checks.archive(folder, tmp_path / "extra.zip", original)
    assert not (tmp_path / "extra.zip").exists()
    assert checks.digest(good) == fingerprint


def test_distribution_inventory():
    approved = (ROOT / "installer/release-files.txt").read_text("utf8").splitlines()
    assert sorted(checks.nameset(approved)) == approved
    sources = checks.resources(ROOT)
    assert all(p.is_file() for p in sources.values())
    probes = {"probes/README.md", "probes/lantern_probe.gd"}
    assert {n for n in approved if n.casefold().startswith("probes/")} == probes
    assert {n for n in sources if n.casefold().startswith("probes/")} == probes
    for name in ("README.md", "LICENSE", "RELINK.md", "licenses/PySide6.cdx.json"):
        assert name in sources
    assert not any(n.endswith((".dll", ".exe", ".log", ".ini", ".pck", ".save", ".db")) for n in approved)
    for path in ("installer/runtime.sha256", "installer/inno.sha256"):
        assert checks.manifest(ROOT / path)


@pytest.mark.parametrize("path", ["probes/extra/build.ps1", "packaging/windows/Probes/extra.cs"])
def test_staging_rejects_extra_probe_sources(tmp_path, path):
    (tmp_path / "installer").mkdir()
    (tmp_path / "installer/release-files.txt").write_text(path + "\n", encoding="utf8")
    with pytest.raises(ValueError, match="Unexpected probe content"):
        checks.resources(tmp_path)


def test_release_secret_gate(tmp_path):
    path = tmp_path / "notes.md"
    path.write_text("api_key=" + "synthetic" * 6, encoding="utf8")
    with pytest.raises(ValueError):
        checks.check_private(path, ROOT)
    path.write_text(str(ROOT), encoding="utf8")
    with pytest.raises(ValueError):
        checks.check_private(path, ROOT)
