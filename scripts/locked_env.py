"""Prepare a NEW Windows x64 CPython 3.13 venv using only reviewed binary wheels."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import sysconfig
import tempfile

LOCK = Path(__file__).absolute().parents[1] / "requirements/windows-py313.lock"
INDEX = "https://pypi.org/simple/"
# The lock is data. Only these fields are translated to pip requirements.
LINE = re.compile(
    r"([a-z0-9]+(?:-[a-z0-9]+)*)==([0-9]+(?:\.[0-9]+)*) --hash=sha256:([a-f0-9]{64})"
    r"  # ([a-z0-9_]+-[0-9.]+-[a-z0-9_.]+-[a-z0-9_]+-(?:win_amd64|any)\.whl)"
)
DIRECT = {"pip", "setuptools", "pyside6-essentials", "pyinstaller", "pytest", "psutil", "pillow"}
PIP = ("-I", "-m", "pip", "--isolated", "--disable-pip-version-check",
       "--no-cache-dir", "--no-input", "--keyring-provider", "disabled")
BINARY = ("--no-deps", "--only-binary=:all:", "--require-hashes")


def safe_path(path, *, missing=False):
    """Check every component before traversing it, including the final entry."""
    path = Path(path).absolute()
    if path.drive.startswith("\\") or ".." in path.parts or ":" in str(path)[2:]:
        raise ValueError("Choose a normal local path without parent traversal")
    for part in (*reversed(path.parents), path):
        try:
            info = part.lstat()
        except FileNotFoundError:
            if missing:
                break
            raise
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Links and reparse points are not permitted")
    return path


def load_lock(path=LOCK):
    rows = {}
    for text in safe_path(path).read_text("ascii").splitlines():
        if not text or text.startswith("#"):
            continue
        match = LINE.fullmatch(text)
        if not match:
            raise ValueError("Unexpected lockfile syntax, pip options and URLs are prohibited")
        name, version, digest, file = match.groups()
        if name in rows or not file.startswith(name.replace("-", "_") + "-" + version + "-"):
            raise ValueError("Duplicate package or mismatched wheel name")
        rows[name] = (version, digest, file)
    if not DIRECT.issubset(rows):
        raise ValueError("Missing required package in the reviewed lock")
    return rows


def verify_wheels(folder, rows):
    folder = safe_path(folder)
    if {p.name for p in folder.iterdir()} != {row[2] for row in rows.values()}:
        raise ValueError("Missing or unexpected wheelhouse entry")
    for name, (_, expected, file) in rows.items():
        path = safe_path(folder / file)
        if not stat.S_ISREG(path.lstat().st_mode):
            raise ValueError("Expected a regular wheel")
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != expected:
            raise ValueError(f"Wheel digest mismatch for {name}")


def clean_env(private):
    if any(os.environ.get(key) for key in (
        "PIP_EXTRA_INDEX_URL", "PIP_INDEX_URL", "PIP_FIND_LINKS", "PIP_TRUSTED_HOST",
        "PIP_CONSTRAINT", "PIP_REQUIREMENT", "PIP_TARGET", "PIP_PREFIX",
    )):
        raise ValueError("Remove pip source/target overrides from this process before building")
    keep = {"SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS"}
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    for key in ("TEMP", "TMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "PROGRAMDATA"):
        env[key] = str(private)
    env["PATH"] = str(Path(os.environ["SystemRoot"]) / "System32")
    env["PIP_CONFIG_FILE"] = os.devnull
    return env


def create(dest, wheelhouse=None):
    if not (sys.flags.isolated and sys.implementation.name == "cpython"
            and sys.version_info[:2] == (3, 13) and sysconfig.get_platform() == "win-amd64"):
        raise ValueError("Use Windows x64 CPython 3.13 with -I")
    dest = safe_path(dest, missing=True)
    if dest.exists():
        raise ValueError("Destination already exists; use a new directory")
    env = clean_env(dest)
    rows = load_lock()
    if wheelhouse:
        wheelhouse = safe_path(wheelhouse)
        if dest.is_relative_to(wheelhouse):
            raise ValueError("The venv must be outside the wheelhouse")
        verify_wheels(wheelhouse, rows)
    dest.parent.mkdir(parents=True, exist_ok=True)
    # No deletion of the destination, even if a command fails.
    with tempfile.TemporaryDirectory(prefix="lock-", dir=dest.parent) as workspace:
        private = Path(workspace)
        env = clean_env(private)
        binary = dest / "Scripts/python.exe"
        requirements = private / "approved.txt"
        requirements.write_text("".join(
            f"{name}=={version} --hash=sha256:{digest}\n"
            for name, (version, digest, _) in rows.items()
        ), encoding="ascii")
        wheels = private / "wheels"
        wheels.mkdir()
        if wheelhouse:
            for _, _, file in rows.values():
                shutil.copyfile(safe_path(wheelhouse / file), wheels / file)
            verify_wheels(wheels, rows)
        safe_path(dest.parent)
        dest.mkdir()
        options = dict(cwd=private, env=env, stdin=subprocess.DEVNULL, check=True)
        subprocess.run([sys.executable, "-I", "-m", "venv", str(dest)], **options)
        if not wheelhouse:
            subprocess.run([
                str(binary), *PIP, "download", *BINARY, "--index-url", INDEX,
                "--dest", str(wheels), "-r", str(requirements)
            ], **options)
        verify_wheels(wheels, rows)
        subprocess.run([
            str(binary), *PIP, "install", *BINARY, "--no-index", "--find-links", str(wheels),
            "--force-reinstall", "-r", str(requirements)
        ], **options)
        subprocess.run([str(binary), *PIP, "check"], **options)
        packages = json.loads(subprocess.run(
            [str(binary), *PIP, "list", "--format=json"], stdout=subprocess.PIPE, **options
        ).stdout)
        actual = {re.sub(r"[-_.]+", "-", p["name"].lower()): p["version"] for p in packages}
        if len(packages) != len(rows) or actual != {k: v[0] for k, v in rows.items()}:
            raise ValueError("Installed packages do not match the reviewed lock")
        print(f"Verified {len(rows)} packages. Use Scripts/python.exe in the new venv.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--dest", type=Path, required=True, help="Fresh, local venv path")
    parser.add_argument("--wheelhouse", type=Path, help="Strictly offline. Must contain exactly the locked wheels")
    args = parser.parse_args()
    try:
        create(args.dest, args.wheelhouse)
    except ValueError as exc:
        sys.exit(str(exc))
    except (OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Environment setup failed ({type(exc).__name__}). Discard any partial venv.")


if __name__ == "__main__":
    main()
