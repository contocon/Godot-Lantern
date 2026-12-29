"""One-click rehearsal: stage a private copy, then configure only that copy."""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import sys
from pathlib import Path

from .autoload import attach, import_project
from .launch import (
    ASSET_CHANGED,
    asset_stamp,
    check_digest,
    directory_id,
    fingerprint,
    program,
    regular,
)
from .observe import instrument_copy
from .safe_paths import InputLimitError, UnsafePath, checked_input, local_path

IGNORE = {
    ".git",
    ".svn",
    ".hg",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    "node_modules",
}
PROBES = (
    Path(sys.executable).parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parents[2]
) / "probes"


def auto_kind(root):
    """Identify a candidate with metadata only, without probing a process."""
    if not root:
        return ""
    try:
        p = local_path(root)
        if p.name.lower() == "project.godot":
            p = p.parent
        if p.is_dir():
            regular(p / "project.godot")
            return "godot"
        return ""
    except (OSError, ValueError):
        return ""


def find_engine():
    """Offer only a local absolute candidate for explicit first-time review."""
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        if not Path(folder).is_absolute():
            continue
        for name in ("godot4", "godot"):
            candidate = Path(folder) / (name + ".exe" if os.name == "nt" else name)
            try:
                return str(program(candidate))
            except (OSError, ValueError):
                pass
    return ""


def _write_copy(entry, out, cancelled, *, hash_contents=False):
    digest = hashlib.sha256() if hash_contents else None
    with checked_input(entry) as src, local_path(out, missing=True).open("xb") as dst:
        while block := src.read(2**20):
            if cancelled():
                raise InterruptedError
            dst.write(block)
            if digest is not None:
                digest.update(block)
    return digest.hexdigest() if digest is not None else None


def _copy(source, dest, cancelled, progress, *, project_files=()):
    source = local_path(source)
    dest = local_path(dest, missing=True)
    if dest.is_relative_to(source) or dest.exists():
        raise ValueError(
            "请将提灯数据目录设在工程外 / Keep Lantern data outside the project"
        )
    files = []
    todo = [source]
    total = count = 0
    while todo:
        folder = local_path(todo.pop(), root=source)
        for entry in folder.iterdir():
            if cancelled():
                raise InterruptedError
            count += 1
            if count > 300_000:
                raise InputLimitError("副本超过 300000 项 / Copy entry limit exceeded")
            key = entry.name.lower()
            if key in IGNORE:
                continue
            if folder == source and key in {".godot", ".import"}:
                continue
            info = local_path(entry, root=source).lstat()
            if stat.S_ISDIR(info.st_mode):
                todo.append(entry)
            elif stat.S_ISREG(info.st_mode):
                total += info.st_size
                files.append((entry, info))
    if shutil.disk_usage(local_path(dest.parent)).free < total + 64 * 1024 * 1024:
        raise OSError("磁盘空间不足 / Insufficient disk space")
    local_path(dest, missing=True).mkdir()
    owner = directory_id(dest)
    pending = dict(project_files)
    copied = {}
    progress(0, len(files))
    for n, (entry, before) in enumerate(files, 1):
        if cancelled():
            raise InterruptedError
        now = local_path(entry, root=source).lstat()
        if (
            not os.path.samestat(now, before)
            or now.st_size != before.st_size
            or now.st_mtime_ns != before.st_mtime_ns
            or directory_id(dest) != owner
        ):
            raise UnsafePath("路径已改变 / Source or destination changed during copy")
        relative = entry.relative_to(source)
        out = dest / relative
        local_path(out.parent, root=dest, missing=True).mkdir(
            parents=True, exist_ok=True
        )
        key = relative.as_posix()
        if key in pending:
            digest = _write_copy(entry, out, cancelled, hash_contents=True)
            check_digest(key, pending.pop(key), digest)
            copied[key] = asset_stamp(out)
        else:
            _write_copy(entry, out, cancelled)
        if n % 100 == 0 or n == len(files):
            progress(n, len(files))
    if pending:
        raise UnsafePath(ASSET_CHANGED)
    progress(0, 0)
    return copied


def copy_project(plan, cancelled, progress):
    """Check bytes during staging, before allocating traces or running the editor."""
    copied = _copy(
        plan.root,
        plan.target,
        cancelled,
        progress,
        project_files=plan.project_files,
    )
    plan.verify_sidecars(plan.target, cancelled)
    return copied


def stage(plan, capture, env, cancelled, copied):
    """Check and instrument only the reviewed source project copy."""
    if plan.method != "godot" or auto_kind(plan.root) != "godot":
        raise ValueError("自动试玩目标已更改 / Automatic target changed")
    folder = plan.target
    # Verify the actual code in the copy before editor plugins can run.
    plan.verify_project(folder, cancelled, before_import=True)
    plan.verify()
    probe = attach(folder, PROBES / "lantern_probe.gd")
    probe_id = fingerprint(folder / probe)
    config = fingerprint(folder / "project.godot")
    plan.verify()
    legacy = import_project(folder, plan.engine, env, capture / "import.log", cancelled)
    observed = {}
    if legacy and probe not in dict(plan.project_files):
        observed = instrument_copy(folder, probe, plan.project_files, cancelled)
    plan.verify_project(folder, cancelled, copied=copied, observed=observed)
    if (
        config != fingerprint(folder / "project.godot")
        or probe_id != fingerprint(folder / probe)
    ):
        raise UnsafePath("预导入时工程文件发生变化 / Project changed during import")
