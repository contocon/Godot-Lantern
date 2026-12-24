"""Local persistence, capture and aggregation. No Qt or engine imports."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import stat
import subprocess
import sys
import tempfile
import zlib
from collections import defaultdict
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

from . import children
from ._parse import normalize
from .enhanced import merge, prepare
from .play import auto_kind, find_engine, keep_state, stage
from .reports import export

__all__ = ["Store", "analyze", "auto_kind", "export", "find_engine", "parse_log"]


def stamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def project(root):
    path = Path(root).resolve()
    if path.name.lower() == "project.godot":
        path = path.parent
    return str(path)


def launch_args(root, snapshot, engine, path):
    """Select an explicit launch target. Never pass a package to the editor."""
    exe = Path(engine).absolute()
    if (
        snapshot.get("format") == "pck"
        or Path(root).suffix.lower() == ".pck"
        and Path(root).is_file()
    ):
        package = Path(root).absolute()
        if package.suffix.lower() != ".pck" or exe != package.with_suffix(".exe"):
            raise ValueError(
                "请选择与 PCK 同目录、同名的游戏程序 / Select the matching game executable"
            )
        for candidate in (package, exe):
            info = candidate.lstat()
            if (
                not stat.S_ISREG(info.st_mode)
                or getattr(info, "st_file_attributes", 0)
                & stat.FILE_ATTRIBUTE_REPARSE_POINT
            ):
                raise ValueError("请使用普通文件 / Regular files required")
        if package.stat().st_size != snapshot["package_size"]:
            raise ValueError("资源包有变化，请重新扫描 / Rescan the changed package")
        args = [str(exe)]
    else:
        exe = exe.resolve(strict=True)
        if exe.name.lower().endswith("_console.exe"):
            sibling = exe.with_name(exe.name[:-12] + ".exe")
            if sibling.is_file():
                exe = sibling
        args = [str(exe), "--path", root]
    return [*args, "--verbose", "--log-file", str(path)]


def pack(value, cancelled=lambda: False):
    compressor = zlib.compressobj(2)
    output = bytearray()
    block = bytearray()
    for chunk in json.JSONEncoder(ensure_ascii=False, separators=(",", ":")).iterencode(
        value
    ):
        block.extend(chunk.encode())
        if len(block) >= 65536:
            if cancelled():
                raise InterruptedError
            output.extend(compressor.compress(block))
            block.clear()
    output.extend(compressor.compress(block))
    output.extend(compressor.flush())
    return bytes(output)


def unpack(value):
    return json.loads(zlib.decompress(value))


_EVIDENCE = (
    "seen",
    "cached",
    "resident",
    "completed",
    "attempts",
    "failed",
    "bank_requests",
)


def _stored_run(body, key):
    run = unpack(body)
    run["id"] = key
    # Older rows have no content binding. Preserve them for historical inspection.
    run.setdefault("fingerprints", {})
    return run


def current_run(snapshot, run):
    """Project a stored observation onto the scanned revision without editing history."""
    if "fingerprints" not in run:
        return run  # direct, in-memory parser output
    hashes = run["fingerprints"]
    files = snapshot["files"]
    same_scan = bool(snapshot.get("snapshot_id")) and snapshot[
        "snapshot_id"
    ] == run.get("snapshot_id")
    stale = {
        p
        for k in _EVIDENCE
        for p in run.get(k, ())
        if p not in files
        or p not in hashes
        or (hashes[p] != files[p].get("hash") or (not hashes[p] and not same_scan))
    }
    # Exclude private comparison data from the export and the projected view.
    view = {k: v for k, v in run.items() if k != "fingerprints"}
    if not stale:
        return view
    for k in _EVIDENCE:
        if k in run:
            view[k] = [p for p in run[k] if p not in stale]
    if "first_frame" in run:
        view["first_frame"] = {
            p: f for p, f in run["first_frame"].items() if p not in stale
        }
    if run.get("sampling"):
        attempts = set(view.get("attempts", ()))
        view["sampling"] = dict(
            run["sampling"],
            requests=len(attempts),
            matched=len(attempts.intersection(view["seen"])),
        )
    view["valid"] = bool(view["seen"]) and run["valid"]
    view.pop("added", None)
    view["warnings"] = [
        *("原始记录 / Original · " + warning for warning in run.get("warnings", ())),
        f"已排除变更或版本未知的路径 / Changed or unverified paths excluded × {len(stale)}",
    ]
    return view


class Store:
    def __init__(self):
        base = (
            Path(sys.executable).parent
            if getattr(sys, "frozen", False)
            else Path(__file__).resolve().parents[2]
        )
        self.home = Path(os.environ.get("LANTERN_HOME", base / "data")).resolve()
        self.home.mkdir(parents=True, exist_ok=True)
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,val TEXT);
                CREATE TABLE IF NOT EXISTS snapshots(id INTEGER PRIMARY KEY,root TEXT,created TEXT,body BLOB);
                CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY,root TEXT,body BLOB);
                CREATE INDEX IF NOT EXISTS ix_scan ON snapshots(root);
                CREATE INDEX IF NOT EXISTS ix_run ON sessions(root);
            """)

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.home / "lantern.db", timeout=15)) as db, db:
            yield db

    def setting(self, key, default=""):
        with self.db() as db:
            return (
                db.execute("SELECT val FROM settings WHERE key=?", (key,)).fetchone()
                or (default,)
            )[0]

    def set_setting(self, key, value):
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, value))

    def recent(self):
        with self.db() as db:
            return [
                r[0]
                for r in db.execute(
                    "SELECT root FROM snapshots GROUP BY root ORDER BY max(id) DESC"
                )
            ]

    def history(self, root):
        with self.db() as db:
            return db.execute(
                "SELECT id,created FROM snapshots WHERE root=? ORDER BY id DESC",
                (project(root),),
            ).fetchall()

    def get(self, id):
        with self.db() as db:
            snapshot = unpack(
                db.execute("SELECT body FROM snapshots WHERE id=?", (id,)).fetchone()[0]
            )

            snapshot["snapshot_id"] = id
            return snapshot

    def runs(self, root):
        with self.db() as db:
            return [
                _stored_run(body, i)
                for i, body in db.execute(
                    "SELECT id,body FROM sessions WHERE root=? ORDER BY id DESC",
                    (project(root),),
                )
            ]

    def scan(self, root, exclude, progress, cancelled):
        from .core import scan

        root = project(root)
        history = self.history(root)
        old = self.get(history[0][0]) if history else None
        if self.home.is_relative_to(root):
            exclude = [*exclude, self.home.relative_to(root).as_posix()]
        target = Path(root)
        if target.suffix.lower() == ".pck" and target.is_file():
            from .pck import scan as scan_pack

            scan = scan_pack
        snapshot = scan(target, exclude, old, progress, cancelled)
        del old
        snapshot["created"] = stamp()
        body = pack(snapshot, cancelled)
        if cancelled():
            raise InterruptedError()
        with self.db() as db:
            snapshot["snapshot_id"] = db.execute(
                "INSERT INTO snapshots(root,created,body) VALUES (?,?,?)",
                (root, snapshot["created"], body),
            ).lastrowid
        return snapshot

    def trace(
        self,
        root,
        snapshot,
        name,
        engine,
        log,
        cancelled,
        *,
        enhanced=False,
        cache_log=None,
        automatic=False,
        progress=lambda *_: None,
    ):
        root = project(root)
        if automatic and log:
            raise ValueError(
                "自动试玩需要启动副本 / Cannot import during automatic play"
            )
        if automatic and self.home.is_relative_to(
            Path(root).parent if snapshot.get("format") == "pck" else Path(root)
        ):
            raise ValueError("请将提灯放在工程外 / Keep Lantern outside the project")
        enhanced = enhanced or automatic
        previous = [current_run(snapshot, r) for r in self.runs(root)]
        method = "log"
        start = stamp()
        with tempfile.TemporaryDirectory(
            dir=self.home, ignore_cleanup_errors=True
        ) as tmp:
            code = None
            stopped = False
            capture = None
            env = children.safe_env()
            if log:
                path = Path(log)
                if enhanced and not cache_log:
                    raise ValueError("请选择同局采样文件 / Choose the matching TSV")
                if enhanced and not path.is_file():
                    raise ValueError("找不到日志 / Missing log")
            else:
                path = Path(tmp) / "capture.log"
                if enhanced:
                    capture, env = prepare(
                        self.home, root, snapshot, previous, cancelled
                    )
                    path = capture / "capture.log"
                    cache_log = capture / "cache.tsv"
                target = root
                if automatic:
                    target, engine, method = stage(
                        self.home,
                        root,
                        engine,
                        Path(tmp),
                        capture,
                        env,
                        cancelled,
                        progress,
                    )
                if cancelled():
                    raise InterruptedError
                args = launch_args(target, snapshot, engine, path)
                console = Path(tmp) / "console.log"
                with (
                    console.open("wb") as output,
                    subprocess.Popen(
                        args,
                        cwd=Path(target) if method == "godot" else Path(args[0]).parent,
                        env=env,
                        stdin=subprocess.DEVNULL,
                        stdout=output,
                        stderr=subprocess.STDOUT,
                        creationflags=children.launch_flags(),
                    ) as proc,
                    children.managed(proc, suspended=True),
                ):
                    while proc.poll() is None:
                        if cancelled():
                            stopped = True
                            proc.terminate()
                            break
                        try:
                            proc.wait(timeout=0.2)
                        except subprocess.TimeoutExpired:
                            pass
                    code = proc.wait()
                stopped = stopped or getattr(proc, "_lantern_forced", False)
                if method == "sts2" and not stopped and code == 0:
                    keep_state(self.home, root, Path(tmp))
                if not path.exists() or not path.stat().st_size:
                    if capture:
                        path = capture / "console.log"
                        console.replace(path)
                    else:
                        path = console
            info = parse_log(path, snapshot, cancelled if log else lambda: False)
            if enhanced:
                info["enhanced"] = True
                if capture:
                    info["capture"] = capture.name
                try:
                    merge(
                        info, snapshot, cache_log, cancelled if log else lambda: False
                    )
                except InterruptedError:
                    raise
                except (OSError, ValueError):
                    if log:
                        raise
                    info["warnings"].append(
                        "探针未返回有效采样，已保留普通日志 / Probe unavailable, log only"
                    )
            if stopped or code:
                info["warnings"].append("运行中断 / Interrupted, exit " + str(code))
            if log:
                info["warnings"].append(
                    "导入时间，来源与完整性未验证 / Import time, source and completeness unverified"
                )
            historical = {
                p for run in previous if run.get("valid") for p in run.get("seen", ())
            }
            info.update(
                snapshot_id=snapshot.get("snapshot_id"),
                fingerprints={
                    p: snapshot["files"][p].get("hash")
                    for k in _EVIDENCE
                    for p in info.get(k, ())
                },
                automatic=automatic,
                method=method if info.get("sampling") else "log",
                added=len(set(info["seen"]) - historical),
                name=name.strip() or start,
                start=start,
                end=stamp(),
                source="import" if log else "launch",
                exit_code=code,
            )
        if Path(tmp).exists():
            info["warnings"].append(
                "临时目录待清理 / Cleanup pending · " + Path(tmp).name
            )
        with self.db() as db:
            info["id"] = db.execute(
                "INSERT INTO sessions(root,body) VALUES (?,?)", (root, pack(info))
            ).lastrowid
        return info


DONE = re.compile(
    r"Completed load for: '((?:res|uid)://.*?)'(?= remapped | at thread |$)"
)
START = re.compile(r"Loading resource: ((?:res|uid)://.*?)(?: remapped: .*|$)")
RESIDENT = re.compile(r"^Resource still in use: (res://.+?) \([^(]+\)$")
FAIL = re.compile(
    r"(?:Failed loading resource: |Failed to load resource: |Cannot open file |Error loading resource: )['\"]?((?:res|uid)://.+)"
)
BANK = re.compile(r"FMOD Sound System: LOADING BANK res://(banks/[^:]+\.bank)")
ATLAS = re.compile(r"\[INFO\] AtlasManager: Loaded (\w{1,128}) with \d+ sprites")
SPRITE = re.compile(r"images/atlases/(\w+)\.sprites/.+\.tres")
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def parse_log(path, snapshot, cancelled=lambda: False):
    files = snapshot["files"]
    aliases = {p.removeprefix("res://"): v for p, v in snapshot["aliases"].items()}
    index = {}
    for p in (*files, *aliases):
        folded = p.casefold()
        target = aliases.get(p, p)
        if index.setdefault(folded, target) != target:
            index[folded] = None
    index.update(
        {
            v["uid"]: p
            for p, v in files.items()
            if v.get("uid") and "Duplicate UID" not in v["errors"]
        }
    )
    resident = set()
    completed = set()
    attempts = set()
    failed = set()
    unmatched = set()
    blocked = set()
    active = set()
    overlapping = set()
    banks = set()
    atlases = {}
    grouped = set()
    unknown = errors = bad = 0
    header = False
    if path.exists():
        with path.open("rb") as src:
            while line := src.readline(1024 * 1024):
                if cancelled():
                    raise InterruptedError()
                text = ANSI.sub("", line.decode("utf-8", "replace")).strip()
                header |= "Godot Engine v4." in text or "MegaDot v4." in text
                errors += int("ERROR:" in text or "CRASH" in text)
                bad += int("\ufffd" in text or len(line) >= 1024 * 1024)
                if bank := BANK.fullmatch(text):
                    if bank[1] in files:
                        banks.add(bank[1])
                    continue
                if atlas := ATLAS.fullmatch(text):
                    if len(atlases) < 4096:
                        atlases.setdefault(atlas[1], 0)
                    continue
                done = DONE.search(text)
                held = RESIDENT.match(text)
                failure = FAIL.search(text)
                match = failure or done or held or START.search(text)
                if match:
                    raw = match[1].removeprefix("res://").replace("\\", "/")
                    if held:
                        raw = raw.partition("::")[0]
                    if failure:
                        raw = raw.rstrip(".'\"")
                    target = aliases.get(
                        raw, raw if raw in files else index.get(raw.casefold())
                    )
                    if target in files:
                        if failure:
                            failed.add(target)
                            blocked.add(raw)
                            active.discard(raw)
                        elif done:
                            if raw not in blocked and raw not in overlapping:
                                completed.add(target)
                            active.discard(raw)
                        elif held:
                            resident.add(target)
                        else:
                            if raw in active:
                                overlapping.add(raw)
                            else:
                                blocked.discard(raw)
                                overlapping.discard(raw)
                            active.add(raw)
                            attempts.add(target)
                    else:
                        unknown += 1
                        if (
                            len(unmatched) < 4096
                            and len(raw) <= 1024
                            and match[1].startswith("res://")
                            and normalize(raw) == raw
                        ):
                            if (
                                (sprite := SPRITE.fullmatch(raw))
                                and sprite[1] in atlases
                                and raw not in grouped
                            ):
                                grouped.add(raw)
                                atlases[sprite[1]] += 1
                            unmatched.add(raw)
    resident -= failed
    seen = completed | resident
    warnings = []
    if failed:
        warnings.append(f"曾加载失败 / Failed at least once × {len(failed)}")
    if banks:
        warnings.append(f"独立音频包请求 / FMOD bank requests × {len(banks)}")
    if atlases:
        warnings.append(
            f"已加载图集 / Loaded atlases × {len(atlases)} · 子路径 / Child paths × {len(grouped)}"
        )
    if not header or bad:
        warnings.append("日志可能不完整 / Header missing or decoding incomplete")
    if not completed:
        warnings.append("加载完成事件 0 / No matching completion events")
    if resident:
        warnings.append(f"退出时驻留 / Resident at exit × {len(resident)}")
    if unknown:
        warnings.append(f"未映射事件 / Unmapped events × {unknown}")
    if errors:
        warnings.append(f"引擎异常 / Engine errors × {errors}")
    if attempts - seen - failed:
        warnings.append(f"仅尝试 / Attempts only × {len(attempts - seen - failed)}")
    return {
        "seen": sorted(seen),
        "completed": sorted(completed),
        "bank_requests": sorted(banks),
        "atlases": atlases,
        "resident": sorted(resident - failed),
        "attempts": sorted(attempts),
        "failed": sorted(failed),
        "unmatched": sorted(unmatched),
        "unmapped_events": unknown,
        "warnings": warnings,
        "valid": bool(seen),
    }


def analyze(snapshot, runs):
    runs = [current_run(snapshot, run) for run in runs]
    observations = defaultdict(list)
    resident = defaultdict(list)
    cached = defaultdict(list)
    attempts = defaultdict(list)
    failures = defaultdict(list)
    for run in runs:
        if run["valid"]:
            for path in run["seen"]:
                observations[path].append(run["id"])
            for path in run.get("cached", ()):
                cached[path].append(run["id"])
            for path in run.get("resident", ()):
                resident[path].append(run["id"])
        failed = set(run.get("failed", ()))
        for path in failed:
            failures[path].append(run["id"])
        for path in set(run.get("attempts", ())) - failed - set(run["seen"]):
            attempts[path].append(run["id"])
    latest = runs[0]["id"] if runs else None
    files = {}
    groups = set()
    stats = {
        "size": 0,
        "count": len(snapshot["files"]),
        "saved": 0,
        "review": 0,
        "observed": 0,
        "attempted": 0,
        "failed": 0,
        "kinds": {},
    }
    for path, f in snapshot["files"].items():
        tags = []
        static = bool(f["refs"]) or path.casefold() == "project.godot"
        hits = observations.get(path, [])
        if hits:
            tags.append("loaded")
            stats["observed"] += 1
            if not static:
                tags.append("dynamic")
        if static:
            tags.append("static")
        if path in attempts:
            tags.append("attempt")
            stats["attempted"] += 1
        if path in failures:
            tags.append("failed")
            stats["failed"] += 1
        if f["errors"]:
            tags.append("limited")
        reason = ""
        if not tags:
            reason = (
                "unreachable"
                if snapshot.get("entry_known", snapshot.get("format") != "pck")
                and f.get("reachable") is False
                else "unobserved"
            )
            tags.append("review")
            stats["review"] += f["size"]
        if group := f["duplicate"]:
            tags.append("duplicate")
            if group in groups:
                stats["saved"] += f["size"]
            groups.add(group)
        kind = stats["kinds"].setdefault(f["kind"], {"size": 0, "count": 0})
        kind["count"] += 1
        kind["size"] += f["size"]
        stats["size"] += f["size"]
        files[path] = dict(
            f,
            tags=tags,
            review_reason=reason,
            runs=hits,
            resident=resident.get(path, []),
            cached=cached.get(path, []),
            attempts=attempts.get(path, []),
            failed=failures.get(path, []),
            latest=latest in hits,
            confidence="limited" if f["errors"] else "standard",
        )
    stats["top"] = sorted(files, key=lambda p: files[p]["size"], reverse=True)[:50]
    return dict(snapshot, files=files, runs=runs, stats=stats)
