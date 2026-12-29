"""Stage only documented app content. Keep developer Qt replacement builds possible."""
from pathlib import Path
import os
import re
import shutil
import stat
import sys

ROOT = Path(__file__).resolve().parents[1]


def excluded(name):
    return bool(re.fullmatch(r"(?:api-ms-win-.+|ucrtbase|msvcp140[^.]*|vcruntime140[^.]*)\.dll", name, re.I))


def normal(path):
    info = path.lstat()
    if (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode) and info.st_nlink == 1)):
        raise ValueError("Unexpected link or device: " + path.name)
    return path


def files(root):
    normal(root)
    for entry in root.iterdir():
        normal(entry)
        if entry.is_dir():
            yield from files(entry)
        else:
            yield entry


def resources(root):
    names = (root / "installer/release-files.txt").read_text("utf8").splitlines()
    result = {}
    for name in names:
        if not name or "\\" in name or ":" in name or ".." in Path(name).parts or Path(name).is_absolute():
            raise ValueError("Unsafe manifest path")
        if name.startswith(("docs/", "examples/", "probes/", "assets/")) or name in {
            "LICENSE", "CHANGELOG.md", "CONTRIBUTING.md",
            "SECURITY.md", "PACKAGING.md", "AGENTS.md"
        }:
            rel = "_internal/" + name if name.startswith("assets/") else name
        elif name.startswith("packaging/windows/"):
            rel = name.removeprefix("packaging/windows/").removesuffix(".in")
        elif name.startswith("packaging/licenses/"):
            rel = name.removeprefix("packaging/")
        else:
            continue
        if rel.casefold().startswith("probes/") and rel not in {"probes/README.md", "probes/lantern_probe.gd"}:
            raise ValueError("Unexpected probe content: " + rel)
        if rel in result:
            if result[rel].read_bytes().replace(b"\r\n", b"\n") != (root / name).read_bytes().replace(b"\r\n", b"\n"):
                raise ValueError("Conflicting resource: " + rel)
            continue
        if Path(rel).suffix.lower() in {".dll", ".pyd", ".exe", ".zip", ".log", ".env", ".db", ".save", ".pck", ".tsv", ".pdb"}:
            raise ValueError("Unexpected app content: " + rel)
        result[rel] = root / name
    return result


def stage(raw, target, root=ROOT):
    raw, target = Path(raw).absolute(), Path(target).absolute()
    if target.exists() or target.is_relative_to(raw) or (raw / "data").exists():
        raise ValueError("Use a new, empty build destination outside the input")
    normal(raw / "Godot-Lantern.exe")
    data = resources(root)
    target.mkdir(parents=True)
    removed = 0
    for path in files(raw):
        rel = path.relative_to(raw).as_posix()
        if excluded(path.name):
            removed += 1
            continue
        if rel != "Godot-Lantern.exe" and not rel.startswith("_internal/"):
            raise ValueError("Unexpected top-level PyInstaller file: " + rel)
        if rel.startswith("_internal/assets/") and rel not in data:
            raise ValueError("Unexpected asset: " + rel)
        dst = target / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dst)
    for rel, path in data.items():
        if path.resolve() != path:
            raise ValueError("Linked resource: " + rel)
        normal(path)
        dst = target / rel
        if rel.startswith("_internal/assets/"):
            if not dst.is_file() or dst.read_bytes() != path.read_bytes():
                raise ValueError("Asset mismatch: " + rel)
            continue
        if dst.exists():
            raise ValueError("Unexpected output collision: " + rel)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dst)
    print("Excluded runtime files:", removed)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: python scripts/stage_windows.py INPUT OUTPUT")
    stage(*sys.argv[1:])
