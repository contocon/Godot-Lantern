"""One-click rehearsal: stage a private copy, then configure only that copy."""

from __future__ import annotations

import json
import shutil
import stat
import subprocess
import sys
from pathlib import Path

from . import children
from .autoload import attach, import_project
from .core import _linked
from .enhanced import profile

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
    if not root:
        return ""
    p = Path(root)
    if p.name.lower() == "project.godot":
        p = p.parent
    if (p / "project.godot").is_file():
        return "godot"
    if p.name.lower() != "slaythespire2.pck" or not p.is_file():
        return ""
    try:
        meta = p.parent / "release_info.json"
        if _linked(meta.lstat()) or meta.stat().st_size > 65536:
            return ""
        ver = json.loads(meta.read_text(encoding="utf-8-sig"))
        if not isinstance(ver, dict) or ver.get("version") != "v0.113.0":
            return ""
        if all(
            f.is_file()
            for f in (
                p.with_suffix(".exe"),
                p.parent / DATA / "sts2.dll",
                p.parent / DATA / "GodotSharp.dll",
            )
        ):
            return "sts2"
    except (OSError, ValueError, RecursionError):
        pass
    return ""


def find_engine():
    for name in ("godot4", "godot"):
        path = shutil.which(name)
        if (
            path
            and Path(path).is_absolute()
            and Path(path).suffix.lower() in ("", ".exe")
        ):
            return path
    return ""


def _copy(source, dest, game, cancelled, progress):
    source = source.resolve(strict=True)
    if dest.resolve().is_relative_to(source) or dest.exists():
        raise ValueError(
            "请将提灯数据目录设在工程外 / Keep Lantern data outside the project"
        )
    files = []
    todo = [source]
    total = 0
    while todo:
        folder = todo.pop()
        for entry in folder.iterdir():
            if cancelled():
                raise InterruptedError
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
            info = entry.lstat()
            if _linked(info):
                raise ValueError(
                    f"副本无法包含链接 / Linked path: {entry.relative_to(source)}"
                )
            if stat.S_ISDIR(info.st_mode):
                todo.append(entry)
            elif stat.S_ISREG(info.st_mode):
                total += info.st_size
                files.append(entry)
    if shutil.disk_usage(dest.parent).free < total + 64 * 1024 * 1024:
        raise OSError("磁盘空间不足 / Insufficient disk space")
    dest.mkdir()
    progress(0, len(files))
    for n, entry in enumerate(files, 1):
        if cancelled():
            raise InterruptedError
        if entry.resolve() != entry or _linked(entry.lstat()):
            raise ValueError("路径已改变 / Source changed during copy")
        out = dest / entry.relative_to(source)
        out.parent.mkdir(parents=True, exist_ok=True)
        with entry.open("rb") as src, out.open("xb") as dst:
            while block := src.read(2**20):
                if cancelled():
                    raise InterruptedError
                dst.write(block)
        if n % 100 == 0 or n == len(files):
            progress(n, len(files))
    progress(0, 0)


def _install(folder, env, log, cancelled):
    src = PROBES / "sts2"
    plugin = folder / "mods/LanternProbe"
    plugin.mkdir(parents=True)
    binary = src / "LanternProbe.dll"
    if binary.is_file():
        shutil.copyfile(binary, plugin / binary.name)
    else:
        dotnet = shutil.which("dotnet")
        if not dotnet:
            raise ValueError(
                "请使用自带模组的便携版，或安装 .NET 9 SDK / Use the bundled adapter or .NET 9 SDK"
            )
        out = folder.parent / "compiler"
        build_env = dict(
            children.safe_env(env),
            LanternGameData=str(folder / DATA),
            DOTNET_CLI_TELEMETRY_OPTOUT="1",
            DOTNET_NOLOGO="1",
            NUGET_PACKAGES=str(out / "packages"),
        )
        with (
            log.open("xb") as stream,
            subprocess.Popen(
                [
                    dotnet,
                    "build",
                    "--disable-build-servers",
                    str(src / "LanternProbe.csproj"),
                    "-c",
                    "Release",
                    "--artifacts-path",
                    str(out),
                    "--configfile",
                    str(src / "NuGet.Config"),
                ],
                cwd=src,
                env=build_env,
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
            if proc.returncode != 0:
                raise RuntimeError(
                    f"模组编译失败，请检查 .NET 9 SDK / Build failed: {log}"
                )
        shutil.copyfile(
            out / "bin/LanternProbe/release/LanternProbe.dll",
            plugin / "LanternProbe.dll",
        )
    shutil.copyfile(src / "LanternProbe.json", plugin / "LanternProbe.json")


def stage(home, root, engine, tmp, capture, env, cancelled, progress):
    kind = auto_kind(root)
    if not kind:
        raise ValueError("此版本请使用日志导入 / Use log import for this build")
    folder = tmp / "play"
    if kind == "godot":
        if not Path(engine).is_file():
            raise ValueError("请选择 Godot 引擎 / Select Godot")
        _copy(Path(root), folder, False, cancelled, progress)
        attach(folder, PROBES / "lantern_probe.gd")
        import_project(folder, engine, env, capture / "import.log", cancelled)
        return str(folder), engine, kind
    pack = Path(root)
    _copy(pack.parent, folder, True, cancelled, progress)
    _install(folder, env, capture / "build.log", cancelled)
    # Only restore state created inside Lantern's own previous rehearsal.
    state = _recover_save(home, root)
    if state.exists():
        _copy(state, folder / "SAVE", False, cancelled, progress)
    return str(folder / pack.name), str(folder / pack.with_suffix(".exe").name), kind


def _recover_save(home, root):
    state = profile(home, root) / "local-save"
    backup = state.with_name("local-save.previous")
    for folder in (state, backup):
        if folder.resolve() != folder or (
            folder.exists() and (not folder.is_dir() or _linked(folder.lstat()))
        ):
            raise ValueError("测试存档路径异常 / Linked profile")
    if not state.exists() and backup.exists():
        backup.rename(state)
    return state


def keep_state(home, root, tmp):
    """Preserve only the test copy's local state, never consult the input SAVE."""
    generated = tmp / "play/SAVE"
    if generated.is_dir() and generated.resolve() == generated:
        state = _recover_save(home, root)
        backup = state.with_name("local-save.previous")
        for folder in (generated, state, backup):
            if not folder.exists():
                continue
            if _linked(folder.lstat()):
                raise ValueError("测试存档包含链接 / Linked save")
            for path in folder.rglob("*"):
                if path.resolve() != path or _linked(path.lstat()):
                    raise ValueError("测试存档包含链接 / Linked save")
        # All directories are on Lantern's volume. Keep one complete prior
        # generation. Retire the older generation with this temporary copy.
        if backup.exists():
            backup.rename(tmp / "retired-save")
        if state.exists():
            state.rename(backup)
        try:
            generated.rename(state)
        except OSError:
            if backup.exists() and not state.exists():
                backup.rename(state)
            raise
