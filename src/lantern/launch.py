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


def compiler():
    """Use the native Program Files SDK host; never resolve from PATH or a project."""
    if os.name == "nt":
        import ctypes

        buf = ctypes.create_unicode_buffer(32768)
        # CSIDL_PROGRAM_FILES (native x64 process).
        if ctypes.windll.shell32.SHGetFolderPathW(0, 0x26, 0, 0, buf) == 0:
            host = Path(buf.value) / "dotnet" / "dotnet.exe"
            try:
                return program(host)
            except FileNotFoundError:
                pass
    raise ValueError("请安装标准位置的 .NET 9 SDK / Install the x64 .NET 9 SDK")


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
    host: Path | None
    bound: tuple
    directories: tuple
    project_files: tuple
    _used: threading.Lock = field(
        default_factory=threading.Lock, compare=False, repr=False
    )

    @property
    def target(self):
        if self.method == "sts2":
            return self.tmp / "play" / self.root.name
        if self.method == "godot":
            return self.tmp / "play"
        return self.root

    @property
    def executable(self):
        return self.target.with_suffix(".exe") if self.method == "sts2" else self.engine

    def verify(self):
        try:
            if any(directory_id(p) != key for p, key in self.directories):
                raise UnsafePath(_CHANGED)
            if any(fingerprint(p) != key for p, key in self.bound):
                raise UnsafePath(_CHANGED)
        except (OSError, ValueError) as err:
            raise UnsafePath(_CHANGED) from err

    def verify_project(self, folder, cancelled, *, copied=None, before_import=False):
        """Check manual inputs or recheck the imported copy just before execution."""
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
            or automatic != (self.method in ("sts2", "godot"))
            or (snapshot.get("format") == "pck") != (self.method in ("sts2", "pck"))
        ):
            raise UnsafePath(_CHANGED)
        self.verify()


def review(home, root, snapshot, engine, *, automatic=False, enhanced=False):
    """Inspect files only. The UI displays this plan before passing it to trace."""
    from .play import DATA, PROBES, auto_kind

    home = local_path(home)
    root = local_path(root)
    pack = snapshot.get("format") == "pck"
    method = auto_kind(root) if automatic else ("pck" if pack else "project")
    host = None
    files = []
    directories = [home, root.parent if pack else root]
    if automatic and (not method or pack != (method == "sts2")):
        raise ValueError("无法自动接入此目标 / Unsupported automatic target")
    if pack:
        engine = program(engine)
        if root.suffix.lower() != ".pck" or engine != root.with_suffix(".exe"):
            raise UnsafePath("请选择同名程序 / Choose the matching EXE")
        if regular(root).stat().st_size != snapshot["package_size"]:
            raise UnsafePath("请重新扫描发行包 / Rescan the package")
        files.append(root)
    else:
        engine = engine_candidate(engine)
        files.append(root / "project.godot")
    files.append(engine)
    if method == "godot":
        files.append(PROBES / "lantern_probe.gd")
    if method == "sts2":
        host = compiler()
        files.extend(
            [
                host,
                root.parent / "release_info.json",
                root.parent / DATA / "sts2.dll",
                root.parent / DATA / "GodotSharp.dll",
            ]
        )
        files.extend(
            PROBES / "sts2" / f
            for f in (
                "global.json",
                "NuGet.Config",
                "LanternProbe.csproj",
                "Measure.cs",
                "LanternProbe.json",
            )
        )
    return Plan(
        root,
        engine,
        method,
        bool(automatic or enhanced),
        snapshot.get("snapshot_id"),
        home / ("tmp-" + uuid4().hex[:16]),
        host,
        tuple((p, fingerprint(p)) for p in files),
        tuple((p, directory_id(p)) for p in directories),
        ()
        if pack
        else tuple(
            (name, item.get("hash")) for name, item in snapshot["files"].items()
        ),
    )
