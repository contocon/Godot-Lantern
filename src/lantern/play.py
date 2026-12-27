"""One-click rehearsal: stage a private copy, then configure only that copy."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

from . import children
from .autoload import attach, import_project
from .enhanced import profile
from .launch import (
    ASSET_CHANGED,
    asset_stamp,
    check_digest,
    check_tree,
    directory_id,
    fingerprint,
    program,
    regular,
)
from .safe_paths import InputLimitError, UnsafePath, checked_input, local_path

DATA = "data_sts2_windows_x86_64"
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
        if p.name.lower() != "slaythespire2.pck":
            return ""
        with checked_input(p.parent / "release_info.json", limit=65536) as stream:
            ver = json.loads(stream.read(65537).decode("utf-8-sig"))
        if not isinstance(ver, dict) or ver.get("version") != "v0.113.0":
            return ""
        for f in (
            p.with_suffix(".exe"),
            p.parent / DATA / "sts2.dll",
            p.parent / DATA / "GodotSharp.dll",
        ):
            regular(f)
        return "sts2"
    except (OSError, ValueError, RecursionError):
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


def _copy(source, dest, game, cancelled, progress, *, project_files=()):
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
            if (
                game
                and folder == source
                and key
                not in {
                    DATA,
                    "controller_config",
                    "release_info.json",
                    "slaythespire2.pck",
                    "slaythespire2.exe",
                    "crashpad_handler.exe",
                }
                and entry.suffix.lower() != ".dll"
            ):
                continue
            if not game and folder == source and key in {".godot", ".import"}:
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
    return _copy(
        plan.root,
        plan.target,
        False,
        cancelled,
        progress,
        project_files=plan.project_files,
    )


def _install(folder, env, log, cancelled, plan):
    """Compile only the reviewed adapter against references in this rehearsal."""
    if cancelled():
        raise InterruptedError
    plan.verify()
    folder = local_path(folder, root=plan.tmp)
    for name in ("sts2.dll", "GodotSharp.dll"):
        entry = regular(folder / DATA / name)
        if not entry.stat().st_size:
            raise ValueError("引用文件为空 / Empty probe reference")
    out = local_path(plan.tmp / "compiler", missing=True)
    if any(c in str(out) for c in ";$%"):
        raise ValueError("请使用不含构建表达式的本地目录 / Choose a simple build path")
    out.mkdir()
    owner = directory_id(out)
    src = out / "src"
    src.mkdir()
    for name in (
        "global.json",
        "NuGet.Config",
        "LanternProbe.csproj",
        "Measure.cs",
        "LanternProbe.json",
    ):
        _write_copy(PROBES / "sts2" / name, src / name, cancelled)
        if fingerprint(src / name)[-1] != fingerprint(PROBES / "sts2" / name)[-1]:
            raise UnsafePath("编译输入已变化 / Adapter inputs changed")
    # No persisted test profile, user MSBuild imports or per-user package sources.
    host = program(plan.host)
    base = children.safe_env(env)
    build_env = dict(
        {
            k: v
            for k, v in base.items()
            if k.upper()
            in {
                "WINDIR",
                "SYSTEMROOT",
                "PATH",
                "PROGRAMFILES",
                "PROGRAMFILES(X86)",
                "PROGRAMW6432",
            }
        },
        LanternGameData=str(folder / DATA),
        DOTNET_CLI_TELEMETRY_OPTOUT="1",
        DOTNET_SKIP_FIRST_TIME_EXPERIENCE="1",
        DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE="1",
        DOTNET_GENERATE_ASPNET_CERTIFICATE="false",
        DOTNET_ADD_GLOBAL_TOOLS_TO_PATH="0",
        DOTNET_MULTILEVEL_LOOKUP="0",
        DOTNET_CLI_HOME=str(out),
        DOTNET_NOLOGO="1",
        NUGET_PACKAGES=str(out / "packages"),
        NUGET_HTTP_CACHE_PATH=str(out / "http-cache"),
    )
    for key in (
        "HOME",
        "APPDATA",
        "LOCALAPPDATA",
        "PROGRAMDATA",
        "USERPROFILE",
        "TEMP",
        "TMP",
    ):
        build_env[key] = str(out)
    plan.verify()
    if cancelled():
        raise InterruptedError
    with (
        local_path(log, missing=True).open("xb") as stream,
        subprocess.Popen(
            [
                str(host),
                "build",
                "--disable-build-servers",
                str(regular(src / "LanternProbe.csproj")),
                "-c",
                "Release",
                "--artifacts-path",
                str(out),
                "--configfile",
                str(regular(src / "NuGet.Config")),
                "-p:ImportDirectoryBuildProps=false",
                "-p:ImportDirectoryBuildTargets=false",
                "-p:ImportDirectoryPackagesProps=false",
                "-p:UseSharedCompilation=false",
                "-p:ImportUserLocationsByWildcardBeforeMicrosoftCommonTargets=false",
                "-p:ImportUserLocationsByWildcardAfterMicrosoftCommonTargets=false",
            ],
            cwd=src,
            env=build_env,
            shell=False,
            stdin=subprocess.DEVNULL,
            stdout=stream,
            stderr=subprocess.STDOUT,
            creationflags=children.launch_flags(),
        ) as proc,
        children.managed(proc, suspended=True),
    ):
        for _ in range(600):
            if cancelled():
                proc.kill()
                raise InterruptedError
            try:
                proc.wait(timeout=0.2)
                break
            except subprocess.TimeoutExpired:
                pass
        else:
            proc.kill()
            raise TimeoutError("编译超时，已中断 / Adapter build timed out")
    if proc.returncode != 0 or getattr(proc, "_lantern_forced", False):
        raise RuntimeError("模组编译失败，请检查 .NET 9 SDK / Adapter build failed")
    if directory_id(out) != owner:
        raise UnsafePath("编译目录已更换 / Build output changed")
    plan.verify()
    release = local_path(out / "bin/LanternProbe/release", root=plan.tmp)
    if any(
        entry.name not in ("LanternProbe.dll", "LanternProbe.deps.json")
        or not local_path(entry, root=release).is_file()
        for entry in release.iterdir()
    ):
        raise UnsafePath("编译输出包含额外文件 / Unexpected adapter outputs")
    binary = regular(release / "LanternProbe.dll")
    if binary.stat().st_size == 0:
        raise ValueError("探针文件为空 / Empty adapter")
    plugin = local_path(folder / "mods/LanternProbe", root=plan.tmp, missing=True)
    plugin.mkdir(parents=True)
    _write_copy(binary, plugin / binary.name, cancelled)
    _write_copy(src / "LanternProbe.json", plugin / "LanternProbe.json", cancelled)


def stage(home, root, engine, tmp, capture, env, cancelled, progress, plan):
    kind = auto_kind(root)
    if not kind or kind != plan.method or tmp != plan.tmp:
        raise ValueError("自动试玩目标已更改 / Automatic target changed")
    folder = tmp / "play"
    if kind == "godot":
        # Verify the actual code in the copy before editor plugins can run.
        plan.verify_project(folder, cancelled, before_import=True)
        plan.verify()
        attach(folder, PROBES / "lantern_probe.gd")
        config = fingerprint(folder / "project.godot")
        plan.verify()
        import_project(folder, engine, env, capture / "import.log", cancelled)
        if config != fingerprint(folder / "project.godot"):
            raise UnsafePath("预导入时工程文件发生变化 / Project changed during import")
        return str(folder), engine, kind
    pack = Path(root)
    _copy(pack.parent, folder, True, cancelled, progress)
    exe = folder / pack.with_suffix(".exe").name
    copied = fingerprint(exe), fingerprint(folder / pack.name)
    _install(folder, env, capture / "build.log", cancelled, plan)
    # Read only Lantern's own prior test profile. Recovery does not move files.
    state = _recover_save(home, root)
    if state.exists():
        _copy(state, folder / "SAVE", False, cancelled, progress)
    if (fingerprint(exe), fingerprint(folder / pack.name)) != copied:
        raise UnsafePath("副本发生变化 / Rehearsal target changed")
    return str(folder / pack.name), str(exe), kind


def _recover_save(home, root):
    state = profile(home, root) / "local-save"
    backup = state.with_name("local-save.previous")
    for folder in (state, backup):
        path = local_path(folder, root=home, missing=True)
        if path.exists() and not path.is_dir():
            raise UnsafePath("测试存档路径异常 / Invalid profile")
    return backup if not state.exists() and backup.exists() else state


def keep_state(home, root, tmp):
    """Commit only the generated test SAVE. Roll both generations back on failure."""
    generated = local_path(tmp / "play/SAVE", root=tmp, missing=True)
    if not generated.is_dir():
        return
    _recover_save(home, root)
    state = profile(home, root) / "local-save"
    backup = state.with_name("local-save.previous")
    retired = state.with_name("retired-" + uuid4().hex)
    owners = {}
    for folder in (generated, state, backup):
        if folder.exists():
            owners[folder] = directory_id(folder)
            check_tree(folder)

    def move(src, dest):
        if directory_id(src) != owners[src] or local_path(dest, missing=True).exists():
            raise UnsafePath("存档目录已更改 / Save destination changed")
        src.rename(dest)
        owners[dest] = owners.pop(src)

    old = current = False
    try:
        if state in owners:
            if backup in owners:
                move(backup, retired)
                old = True
            move(state, backup)
            current = True
        move(generated, state)
    except (ValueError, OSError):
        if current:
            move(backup, state)
        if old:
            move(retired, backup)
        raise
    if old:
        # If retirement itself fails keep the extra generation outside cleanup.
        try:
            move(retired, tmp / "retired-save")
        except (ValueError, OSError):
            pass
