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
from .safe_paths import local_path, rows

TSV_BYTES = 256 << 20
TSV_LINES = 5_000_000
TSV_WIDTH = (128 << 10) - 1


def aliases_for(snapshot):
    aliases = {}
    for name, target in snapshot["aliases"].items():
        key = name.removeprefix("res://")
        if normalize(key) != key or aliases.setdefault(key, target) != target:
            raise ValueError("资源映射有冲突 / Ambiguous resource aliases")
    return aliases


def profile(home, root):
    key = hashlib.sha256(os.path.normcase(str(root)).encode()).hexdigest()[:20]
    return Path(home) / "profiles" / key


def prepare(home, root, snapshot, previous, cancelled):
    if cancelled():
        raise InterruptedError()
    aliases = aliases_for(snapshot)
    home = local_path(home)
    private = profile(home, root)
    traces = local_path(home / "traces", root=home, missing=True)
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
        folder = local_path(private / name, root=home, missing=True)
        folder.mkdir(parents=True, exist_ok=True)
        env[name] = str(local_path(folder, root=home))
    traces.mkdir(exist_ok=True)
    local_path(traces, root=home)
    dest = local_path(tempfile.mkdtemp(dir=traces, prefix="run-"), root=traces)
    env["LANTERN_TRACE_DIR"] = str(dest)
    hot = set()
    for run in previous[:3]:
        hot.update(run.get("attempts", ()))
        hot.update(run.get("cached", ()))

    def create(name):
        path = local_path(dest / name, root=dest, missing=True)
        return path.open("x", encoding="utf8", newline="\n")

    with create("paths.txt") as all_paths, create("priority.txt") as priority:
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
    aliases = aliases_for(snapshot)
    frames = rounds = invalid = unknown = 0
    pending = {}
    returned = set()
    pending_returns = set()
    finished = False
    req = set(info.get("attempts", ()))
    first = {}
    times = []
    stride = 1
    for line in rows(path, cancelled, size=TSV_BYTES, count=TSV_LINES, width=TSV_WIDTH):
        try:
            parts = line.decode("utf-8-sig").rstrip("\r\n").split("\t")
            frame = int(parts[0])
            if finished or frame != frames + 1 or not line.endswith(b"\n"):
                raise ValueError
            if parts[1:] == ["end"] and frames and not pending and pending_returns:
                # The final main-thread callbacks may run after our last poll.
                # Commit their observations without fabricating another timed frame.
                returned.update(pending_returns)
                pending_returns.clear()
                finished = True
            elif len(parts) == 4 and parts[1] == "#":
                elapsed = float(parts[2].replace(",", "."))
                index = int(parts[3])
                if not math.isfinite(elapsed) or not 0 <= elapsed <= 1e12 or index < 0:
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
                returned.update(pending_returns)
                pending_returns.clear()
            elif (
                len(parts) == 2 or (len(parts) == 3 and parts[1] == "+")
            ) and parts[-1].startswith("res://"):
                raw = parts[-1][6:]
                if normalize(raw) != raw:
                    raise ValueError
                target = aliases.get(raw, raw)
                if target not in snapshot["files"]:
                    unknown += 1
                elif len(parts) == 3:
                    # A successful return or an instantiated scene, never a cache hit.
                    if target in req:
                        pending_returns.add(target)
                    else:
                        unknown += 1
                elif target not in first:
                    pending[target] = frame
            else:
                raise ValueError
        except (ValueError, UnicodeError):
            invalid += 1
    if not frames or (unknown and not first and not returned):
        raise ValueError(
            "采样格式有误或与当前快照不匹配 / Invalid or unrelated probe capture"
        )
    notes = info["warnings"]
    invalid += len(pending_returns)
    if invalid or pending or unknown:
        notes.append(
            f"跳过异常行或未映射记录 / Skipped probe records × {invalid + len(pending) + unknown}"
        )
    if returned:
        notes[:] = [s for s in notes if not s.startswith("加载完成事件 0 /")]
        info["completed"] = sorted(set(info.get("completed", ())) | returned)
        notes.append(f"加载返回或场景实例 / Returned or instantiated × {len(returned)}")
    seen = set(info["seen"]) | first.keys() | returned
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
