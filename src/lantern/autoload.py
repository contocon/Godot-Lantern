"""Attach an optional cache observer only inside a prepared disposable copy."""

from __future__ import annotations

import os
import re
import stat
import subprocess
import time
from pathlib import Path

from . import children
from .core import _linked
from .launch import program
from .safe_paths import checked_input, local_path

_HEADER = re.compile(r"(?m)^[ \t]*\[autoload\][ \t]*(?:;[^\r\n]*)?(?:\r?\n|\Z)")
_LIMIT = 300


def _config(folder: Path) -> Path:
    folder = local_path(folder)
    settings = folder / "project.godot"
    info = settings.lstat()
    if (
        folder.resolve() != folder
        or _linked(folder.lstat())
        or _linked(info)
        or not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
    ):
        raise ValueError("请使用独立工程副本 / Standalone project copy required")
    return settings


def attach(folder: Path, probe: Path) -> str:
    """Register the bundled probe and return its resource key without res://."""
    config = _config(folder)
    with checked_input(config, limit=8 * 1024**2) as stream:
        original = stream.read(8 * 1024**2 + 1)
    with checked_input(probe, limit=1024**2) as stream:
        source = stream.read(1024**2 + 1)
    text = original.decode("utf-8-sig")
    newline = "\r\n" if "\r\n" in text else "\n"
    headers = list(_HEADER.finditer(text))
    head = headers[0] if headers else None
    section = (
        re.split(r"(?m)^[ \t]*\[", text[head.end() :], maxsplit=1)[0] if head else ""
    )
    if len(headers) > 1:
        raise ValueError("自动加载节重复 / Multiple autoload sections")
    names = {p.name.casefold() for p in folder.iterdir()}
    keys = {m[1].casefold() for m in re.finditer(r'(?m)^[ \t]*"?(\w+)"?[ \t]*=', text)}
    for i in range(len(names) + len(keys) + 1):
        suffix = str(i) if i else ""
        filename = f"lantern_probe{suffix}.gd"
        key = f"LanternProbe{suffix}"
        script = config.parent / filename
        if filename in names:
            if head and re.search(
                r'(?m)^[ \t]*\w+[ \t]*=[ \t]*"\*?res://' + re.escape(filename) + r'"',
                section,
            ):
                info = script.lstat()
                if (
                    stat.S_ISREG(info.st_mode)
                    and not _linked(info)
                    and info.st_size == len(source)
                    and script.read_bytes() == source
                ):
                    return filename
            continue
        if key.casefold() not in keys and filename + ".uid" not in names:
            break
    else:
        raise ValueError("探针名称冲突 / Probe name conflict")
    entry = f'{key}="*res://{filename}"{newline}'
    if head:
        offset = head.end()
        text = (
            text[:offset]
            + ("" if text[:offset].endswith("\n") else newline)
            + entry
            + text[offset:]
        )
    else:
        text += newline + "[autoload]" + newline + entry
    with script.open("xb") as out:
        out.write(source)
    if _config(folder) != config:
        raise ValueError("工程配置已更换 / Changed project config")
    with config.open("r+b") as out:
        if (
            os.fstat(out.fileno()).st_nlink != 1
            or out.read(len(original) + 1) != original
        ):
            raise ValueError("工程配置已更换 / Changed project config")
        out.seek(0)
        out.write(
            text.encode(
                "utf-8-sig" if original.startswith(b"\xef\xbb\xbf") else "utf-8"
            )
        )
        out.truncate()
    return filename


def import_project(folder: Path, engine: str, env: dict, log: Path, cancelled):
    """Import assets before tracing. Keep the observer dormant in the editor."""
    if cancelled():
        raise InterruptedError()
    _config(folder)
    child = children.safe_env(env)
    for name in ("APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME"):
        if not child.get(name) or child[name] == os.environ.get(name):
            raise ValueError("请使用独立测试环境 / Isolated profile required")
    exe = program(engine)
    editor_log = local_path(log.with_name("editor.log"), missing=True)
    if editor_log.exists():
        raise ValueError("Editor log already exists")
    args = [
        str(exe),
        "--headless",
        "--audio-driver",
        "Dummy",
        "--path",
        str(folder.absolute()),
        "--log-file",
        str(editor_log),
        "--import",
    ]
    with (
        local_path(log, missing=True).open("xb") as out,
        subprocess.Popen(
            args,
            cwd=folder,
            shell=False,
            env=child,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            creationflags=children.launch_flags(),
        ) as proc,
        children.managed(proc, suspended=True),
    ):
        deadline = time.monotonic() + _LIMIT
        try:
            while proc.poll() is None:
                if cancelled():
                    raise InterruptedError()
                if time.monotonic() >= deadline:
                    raise TimeoutError("工程导入超时，已中断 / Import timed out")
                try:
                    proc.wait(timeout=0.2)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    if proc.returncode or getattr(proc, "_lantern_forced", False):
        raise RuntimeError(f"工程导入失败 / Import failed ({proc.returncode})")
    # The GUI executable need not forward stdout to its parent on Windows.
    try:
        with checked_input(editor_log) as output:
            header = output.readline(256)
    except FileNotFoundError:
        return False
    return header.startswith(b"Godot Engine v4.5.")
