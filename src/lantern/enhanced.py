"""Optional Godot probe transport. All capture files stay in Lantern's data tree."""

from __future__ import annotations

import hashlib
import math
import os
import statistics
import tempfile
from pathlib import Path

from . import children
from ._parse import normalize


def profile(home, root):
    key = hashlib.sha256(os.path.normcase(str(root)).encode()).hexdigest()[:20]
    return Path(home) / "profiles" / key


def prepare(home, root, snapshot, previous, cancelled):
    private = profile(home, root)
    env = children.safe_env()
    for name in [
        "APPDATA",
        "LOCALAPPDATA",
        "TEMP",
        "TMP",
        "USERPROFILE",
        "HOME",
        "DOTNET_CLI_HOME",
        "DOTNET_BUNDLE_EXTRACT_BASE_DIR",
        "XDG_DATA_HOME",
        "XDG_CONFIG_HOME",
        "XDG_CACHE_HOME",
    ]:
        folder = private / name
        if folder.resolve() != folder:
            raise ValueError("测试目录包含链接 / Linked profile directory")
        folder.mkdir(parents=True, exist_ok=True)
        env[name] = str(folder)
    traces = Path(home) / "traces"
    if traces.resolve() != traces:
        raise ValueError("采样目录包含链接 / Linked trace directory")
    traces.mkdir(exist_ok=True)
    dest = Path(tempfile.mkdtemp(dir=traces, prefix="run-"))
    env["LANTERN_TRACE_DIR"] = str(dest)
    aliases = {k.removeprefix("res://"): v for k, v in snapshot["aliases"].items()}
    hot = set()
    for run in previous[:3]:
        hot.update(run.get("attempts", ()))
        hot.update(run.get("cached", ()))
    with (
        (dest / "paths.txt").open("w", encoding="utf8", newline="\n") as all_paths,
        (dest / "priority.txt").open("w", encoding="utf8", newline="\n") as priority,
    ):
        for p in sorted(snapshot["files"].keys() | aliases.keys()):
            if cancelled():
                raise InterruptedError()
            if normalize(p) != p or any(ch in p for ch in "\t\r\n"):
                continue
            line = "res://" + p + "\n"
            all_paths.write(line)
            if aliases.get(p, p) in hot:
                priority.write(line)
    return dest, env


def merge(info, snapshot, path, cancelled):
    """Commit a frame only after its timing row. Keep memory bounded on long sessions."""
    path = Path(path)
    if not path.is_file() or path.is_symlink():
        raise ValueError("找不到采样文件 / Missing probe file")
    aliases = {k.removeprefix("res://"): v for k, v in snapshot["aliases"].items()}
    frames = rounds = invalid = unknown = 0
    pending = {}
    first = {}
    times = []
    stride = 1
    with path.open("rb") as stream:
        while line := stream.readline(131072):
            if cancelled():
                raise InterruptedError()
            if len(line) >= 131072:
                raise ValueError("采样行过长 / Oversized probe row")
            try:
                parts = line.decode("utf-8-sig").rstrip("\r\n").split("\t")
                frame = int(parts[0])
                if frame != frames + 1 or not line.endswith(b"\n"):
                    raise ValueError
                if len(parts) == 4 and parts[1] == "#":
                    elapsed = float(parts[2].replace(",", "."))
                    index = int(parts[3])
                    if (
                        not math.isfinite(elapsed)
                        or not 0 <= elapsed <= 1e12
                        or index < 0
                    ):
                        raise ValueError
                    frames = frame
                    if frames % stride == 0:
                        times.append(elapsed)
                        if len(times) >= 131072:
                            times = times[1::2]
                            stride *= 2
                    rounds += index == 0
                    first.update(pending)
                    pending.clear()
                elif len(parts) == 2 and parts[1].startswith("res://"):
                    raw = parts[1][6:]
                    if normalize(raw) != raw:
                        raise ValueError
                    target = aliases.get(raw, raw)
                    if target not in snapshot["files"]:
                        unknown += 1
                    elif target not in first:
                        pending[target] = frame
                else:
                    raise ValueError
            except (ValueError, UnicodeError):
                invalid += 1
    if not frames or (unknown and not first):
        raise ValueError(
            "采样格式有误或与当前快照不匹配 / Invalid or unrelated probe capture"
        )
    notes = info["warnings"]
    if invalid or pending or unknown:
        notes.append(
            f"跳过异常行或未映射记录 / Skipped probe records × {invalid + len(pending) + unknown}"
        )
    req = set(info["attempts"])
    seen = set(info["seen"]) | first.keys()
    matched = len(req & seen)
    times.sort()
    stats = {
        "frames": frames,
        "rounds": rounds,
        "median_us": statistics.median(times),
        "p95_us": times[int(0.95 * len(times))],
        "matched": matched,
        "requests": len(req),
        "timing_stride": stride,
    }
    info.update(
        first_frame=first,
        cached=sorted(first),
        sampling=stats,
        seen=sorted(seen),
        valid=bool(seen),
    )
    notes[:] = [s for s in notes if not s.startswith("仅尝试 /")]
    unresolved = req - seen - set(info["failed"])
    if unresolved:
        notes.append(f"仅尝试 / Attempts only × {len(unresolved)}")
    notes.append(f"缓存命中 / Cached × {len(first)} · {frames} 帧 / frames")
