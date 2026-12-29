"""A single review covers one specific launch, including preparation tools."""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

from .safe_paths import UnsafePath, checked_input, local_path

_CHANGED = "运行目标已变化，请重新确认 / Launch target changed. Review again."
ASSET_CHANGED = "工程资源已变化或缺失，请重新扫描 / Project asset changed or missing. Rescan."
_CODE = (".gd", ".gdc", ".cs", ".gdextension", ".dll", ".tscn", ".tres")


def regular(path):
    path = local_path(path)
    if not stat.S_ISREG(path.lstat().st_mode):
        raise UnsafePath("请选择普通文件 / Choose a regular file")
    return path


def check_package(path, snapshot):
    """Reject a replaced package before attributing a run to the scanned assets."""
    from .core import _signature

    current = _signature(regular(path).stat())
    expected = snapshot.get("_cache", {}).get("package_signature")
    if expected != current or snapshot.get("package_size") != current[0]:
        raise UnsafePath("发行包已变化或缺少版本信息，请重新扫描 / Rescan the package")


def program(path):
    if not Path(path).is_absolute() or (
        os.name == "nt" and Path(path).suffix.lower() != ".exe"
    ):
        raise UnsafePath("请选择程序的完整路径 / Choose an absolute executable path")
    return regular(path)


def engine_candidate(path):
    """Normalize a console wrapper once, before showing the actual target."""
    exe = program(path)
    if exe.name.lower().endswith("_console.exe"):
        gui = exe.with_name(exe.name[:-12] + ".exe")
        try:
            return program(gui)
        except FileNotFoundError:
            pass
    return exe


def directory_id(path):
    info = local_path(path).lstat()
    if not stat.S_ISDIR(info.st_mode) or not info.st_ino:
        raise UnsafePath("无法确认目录归属 / Directory identity unavailable")
    return info.st_dev, info.st_ino


def asset_stamp(path):
    """Check a copied asset for changes without reading its contents again."""
    info = regular(path).lstat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def check_digest(name, expected, digest):
    if digest != expected:
        raise UnsafePath(
            "工程代码已变化，请重新扫描 / Project code changed. Rescan."
            if name.lower().endswith(_CODE)
            else ASSET_CHANGED
        )


def fingerprint(path):
    """Bind the file ID and revision, plus contents for small launch inputs."""
    path = regular(path)
    info = path.lstat()
    digest = None
    if info.st_size <= 8 * 1024 * 1024:
        with checked_input(path, limit=8 * 1024 * 1024) as stream:
            digest = hashlib.file_digest(stream, "sha256").digest()
    return (
        info.st_dev,
        info.st_ino,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
        digest,
    )


def check_tree(root):
    """Do not walk through a replaced directory or hand links to cleanup."""
    root = local_path(root)
    pending = [root]
    while pending:
        for entry in local_path(pending.pop(), root=root).iterdir():
            if local_path(entry, root=root).is_dir():
                pending.append(entry)


@contextmanager
def workspace(home, plan):
    home = local_path(home)
    tmp = local_path(plan.tmp, root=home, missing=True)
    tmp.mkdir()
    owner = directory_id(tmp)
    try:
        yield tmp
    finally:
        # A compromised, locked or replaced directory stays in place for inspection.
        try:
            if directory_id(tmp) == owner:
                check_tree(tmp)
                if directory_id(tmp) == owner:
                    shutil.rmtree(tmp)
        except (OSError, ValueError):
            pass


@dataclass(frozen=True)
class Plan:
    root: Path
    engine: Path
    method: str
    enhanced: bool
    snapshot_id: int | None
    tmp: Path
    bound: tuple
    directories: tuple
    project_files: tuple
    sidecars: tuple = ()
    source_patterns: tuple = ()
    _used: threading.Lock = field(
        default_factory=threading.Lock, compare=False, repr=False
    )

    @property
    def target(self):
        if self.method == "godot":
            return self.tmp / "play"
        return self.root

    def verify(self):
        try:
            if any(directory_id(p) != key for p, key in self.directories):
                raise UnsafePath(_CHANGED)
            if any(fingerprint(p) != key for p, key in self.bound):
                raise UnsafePath(_CHANGED)
        except (OSError, ValueError) as err:
            raise UnsafePath(_CHANGED) from err

    def verify_sidecars(self, folder, cancelled):
        """Check the input inventory before Godot may regenerate import metadata."""
        from .core import _walk

        expected = dict(self.sidecars)
        sources = {path.casefold() for path, _ in self.project_files}
        root = Path(folder)
        warnings = []
        for name, _ in _walk(root, self.source_patterns, cancelled, warnings, set()):
            stem, _, suffix = name.rpartition(".")
            if suffix.lower() not in {"uid", "import"} or stem.casefold() not in sources:
                continue
            if name not in expected:
                raise UnsafePath(ASSET_CHANGED)
            digest = hashlib.sha256()
            try:
                with checked_input(local_path(root / name, root=root)) as stream:
                    while block := stream.read(1024**2):
                        if cancelled():
                            raise InterruptedError
                        digest.update(block)
            except FileNotFoundError as err:
                raise UnsafePath(ASSET_CHANGED) from err
            check_digest(name, expected.pop(name), digest.hexdigest())
        if expected or any(w.startswith(("Cannot stat:", "Cannot read directory:")) for w in warnings):
            raise UnsafePath(ASSET_CHANGED)

    def verify_project(
        self, folder, cancelled, *, copied=None, before_import=False, observed=None
    ):
        """Check manual inputs or recheck the imported copy just before execution."""
        if copied is None and not before_import and observed is None:
            self.verify_sidecars(folder, cancelled)
        for name, expected in self.project_files:
            if cancelled():
                raise InterruptedError
            code = name.lower().endswith(_CODE)
            if before_import and not code and name != "project.godot":
                # The copy loop already verified the source bytes as it wrote them.
                continue
            if copied is not None and name == "project.godot":
                # The staged config was checked before attach and across import.
                continue
            try:
                path = local_path(Path(folder) / name, root=folder)
                if (
                    copied is not None
                    and not code
                    and asset_stamp(path) == copied[name]
                ):
                    continue
                digest = hashlib.sha256()
                with checked_input(path) as stream:
                    while block := stream.read(1024**2):
                        if cancelled():
                            raise InterruptedError
                        digest.update(block)
            except FileNotFoundError as err:
                raise UnsafePath(ASSET_CHANGED) from err
            if observed and name.endswith(".gd"):
                expected = observed.get(name, expected)
            check_digest(name, expected, digest.hexdigest())

    def consume(self, home, root, snapshot, engine, enhanced, automatic):
        if not self._used.acquire(blocking=False):
            raise ValueError("请重新确认 / New confirmation required")
        if (
            self.tmp.parent != local_path(home)
            or self.root != local_path(root)
            or self.engine != program(engine)
            or self.snapshot_id != snapshot.get("snapshot_id")
            or self.enhanced != bool(enhanced or automatic)
            or automatic != (self.method == "godot")
            or (snapshot.get("format") == "pck") != (self.method == "pck")
        ):
            raise UnsafePath(_CHANGED)
        self.verify()


def review(home, root, snapshot, engine, *, automatic=False, enhanced=False):
    """Inspect files only. The UI displays this plan before passing it to trace."""
    from .play import PROBES, auto_kind

    home = local_path(home)
    root = local_path(root)
    pack = snapshot.get("format") == "pck"
    method = auto_kind(root) if automatic else ("pck" if pack else "project")
    files = []
    directories = [home, root.parent if pack else root]
    if automatic and (pack or method != "godot"):
        raise ValueError("无法自动接入此目标 / Unsupported automatic target")
    if pack:
        engine = program(engine)
        if root.suffix.lower() != ".pck" or engine != root.with_suffix(".exe"):
            raise UnsafePath("请选择同名程序 / Choose the matching EXE")
        check_package(root, snapshot)
        files.append(root)
    else:
        engine = engine_candidate(engine)
        files.append(root / "project.godot")
    files.append(engine)
    if method == "godot":
        files.append(PROBES / "lantern_probe.gd")
    sides = []
    if not pack:
        for item in snapshot["files"].values():
            cache = item.get("_cache", {})
            sig = cache.get("signature", ())
            if len(sig) >= 3 and sig[2] and not cache.get("sides"):
                # Older scans have file metadata only. Rescan to bind actual bytes.
                raise UnsafePath(ASSET_CHANGED)
            sides.extend((name, digest) for name, digest in cache.get("sides", ()))
    return Plan(
        root,
        engine,
        method,
        bool(automatic or enhanced),
        snapshot.get("snapshot_id"),
        home / ("tmp-" + uuid4().hex[:16]),
        tuple((p, fingerprint(p)) for p in files),
        tuple((p, directory_id(p)) for p in directories),
        ()
        if pack
        else tuple(
            (name, item.get("hash")) for name, item in snapshot["files"].items()
        ),
        tuple(sides),
        tuple(snapshot.get("_cache", {}).get("source_patterns", ())),
    )
