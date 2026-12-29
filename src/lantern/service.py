"""Local persistence, capture and aggregation. No Qt or engine imports."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import zlib
from collections import defaultdict
from contextlib import closing, contextmanager, nullcontext
from datetime import datetime
from pathlib import Path

from . import children, launch, safe_paths
from ._parse import normalize
from .enhanced import aliases_for, merge, prepare
from .play import auto_kind, find_engine, stage
from .reports import export

__all__ = ["Store", "analyze", "auto_kind", "export", "find_engine", "parse_log"]
HISTORY_BYTES = 512 << 20


def stamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def project(root):
    path = safe_paths.local_path(root, missing=True)
    if path.name.lower() == "project.godot":
        path = path.parent
    if os.name == "nt":
        # Keep the on-disk spelling for new rows. A removed project still has history.
        try:
            resolved = path.resolve(strict=True)
        except FileNotFoundError:
            pass
        else:
            if os.path.normcase(str(path)) == os.path.normcase(str(resolved)):
                path = safe_paths.local_path(resolved)
    return str(path)


def _same_project(left, right):
    """Only coalesce old Windows case variants if both identify the same local file."""
    if left == right:
        return True
    if os.name != "nt" or os.path.normcase(left) != os.path.normcase(right):
        return False
    try:
        a = safe_paths.local_path(left)
        b = safe_paths.local_path(right)
        return a.samefile(b)
    except (ValueError, OSError):
        return False


def _history_rows(db, root, *, sessions=False):
    root = project(root)
    table, field = ("sessions", "body") if sessions else ("snapshots", "created")
    names = [root]
    if os.name == "nt":
        # Previously stored spellings can differ between scans and runs. Leave
        # historical rows intact, including their original IDs and timestamps.
        for (old,) in db.execute(f"SELECT DISTINCT root FROM {table}"):
            if old and old != root and _same_project(root, old):
                names.append(old)
    slots = ",".join("?" for _ in names)
    return db.execute(
        f"SELECT id,{field} FROM {table} WHERE root IN ({slots}) ORDER BY id DESC",
        names,
    )


def launch_args(root, snapshot, engine, path):
    """Select an explicit launch target. Never pass a package to the editor."""
    exe = launch.program(engine)
    source = safe_paths.local_path(root)
    if snapshot.get("format") == "pck" or (
        source.suffix.lower() == ".pck" and source.is_file()
    ):
        if source.suffix.lower() != ".pck" or exe != source.with_suffix(".exe"):
            raise ValueError(
                "请选择与 PCK 同目录、同名的游戏程序 / Select the matching game executable"
            )
        launch.check_package(source, snapshot)
        args = [str(exe)]
    else:
        launch.regular(source / "project.godot")
        args = [str(exe), "--path", str(source)]
    return [*args, "--verbose", "--log-file", str(path)]


def pack(value, cancelled=lambda: False):
    compressor = zlib.compressobj(2)
    output = bytearray()
    block = bytearray()
    total = 0
    for chunk in json.JSONEncoder(ensure_ascii=False, separators=(",", ":")).iterencode(
        value
    ):
        encoded = chunk.encode()
        total += len(encoded)
        if total > HISTORY_BYTES:
            raise safe_paths.InputLimitError(
                f"记录过大 / History record limit: {HISTORY_BYTES} bytes"
            )
        block.extend(encoded)
        if len(block) >= 65536:
            if cancelled():
                raise InterruptedError
            output.extend(compressor.compress(block))
            block.clear()
    output.extend(compressor.compress(block))
    output.extend(compressor.flush())
    return bytes(output)


def unpack(value):
    inflater = zlib.decompressobj()
    raw = inflater.decompress(value, HISTORY_BYTES + 1)
    if len(raw) > HISTORY_BYTES:
        raise safe_paths.InputLimitError(
            f"记录过大 / History record limit: {HISTORY_BYTES} bytes"
        )
    if not inflater.eof or inflater.unused_data:
        raise ValueError("历史记录不完整 / Invalid history record")
    return json.loads(raw)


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
    run.setdefault("start", "—")
    run.setdefault("end", "—")
    return run


def _revision(snapshot, cancelled=lambda: False, *, legacy=False):
    """Bind observations to scanned content, independent of scan ID, times and order."""
    slot = "legacy_revision" if legacy else "revision"
    cached = snapshot.get("_cache", {}).get(slot)
    if cached:
        return cached
    digest = hashlib.sha256(snapshot.get("format", "project").encode())
    files = snapshot["files"]
    metadata_only = False
    for index, path in enumerate(sorted(files)):
        if not index % 1024 and cancelled():
            raise InterruptedError
        row = files[path]
        # Boundary-safe encoding. Neither source text nor user paths go into a run.
        cache = row.get("_cache", {})
        sides = cache.get("sides")
        # Pre-upgrade scans only recorded sidecar identities. Require the exact
        # same set and signatures in that case, including additions/removals.
        sig = cache.get("signature", ())
        if (
            (legacy or not sides)
            and snapshot.get("format") != "pck"
            and len(sig) >= 3
            and sig[2]
        ):
            sides = ["stat", sig[2]]
            metadata_only = True
        data = [path, row.get("hash"), row.get("uid"), sides]
        digest.update(json.dumps(data, separators=(",", ":")).encode("ascii"))
    value = ("legacy:" if metadata_only else "") + digest.hexdigest()
    if legacy and "_cache" in snapshot:
        snapshot["_cache"][slot] = value
    return value


def current_run(snapshot, run):
    """Keep previous observations queryable without crediting another revision."""
    if "fingerprints" not in run:
        return run  # A projected view or fresh, in-memory parser output.
    hashes = run["fingerprints"]
    files = snapshot["files"]
    same_scan = bool(snapshot.get("snapshot_id")) and snapshot[
        "snapshot_id"
    ] == run.get("snapshot_id")
    revision = run.get("revision")
    matches = (
        _revision(snapshot, legacy=revision.startswith("legacy:")) == revision
        if revision else same_scan
    )
    view = {k: v for k, v in run.items() if k not in ("fingerprints", "revision")}
    if matches and all(
        p in files
        and p in hashes
        and hashes[p] == files[p].get("hash")
        and (hashes[p] or same_scan)
        for key in _EVIDENCE
        for p in run.get(key, ())
    ):
        if revision and revision.startswith("legacy:"):
            view["warnings"] = [
                *view.get("warnings", ()),
                "旧快照的附属文件按文件信息核对，建议复测。 / "
                "Legacy sidecars matched by metadata. Retest recommended.",
            ]
        return view

    view["historical"] = True
    view["history_seen"] = list(run.get("seen", ())) if run.get("valid") else []
    for key in (*_EVIDENCE, "unmatched", "requests"):
        if key in view:
            view[key] = []
    for key in ("sampling", "added", "unmapped_events", "atlases"):
        view.pop(key, None)
    if "first_frame" in view:
        view["first_frame"] = {}
    view["valid"] = False
    view["warnings"] = [
        "历史记录，版本不同或无法核对。请在当前版本复测。 / "
        "Historical run. The revision differs or is unknown. Retest this version."
    ]
    return view


class Store:
    def __init__(self):
        base = (
            Path(sys.executable).parent
            if getattr(sys, "frozen", False)
            else Path(__file__).resolve().parents[2]
        )
        self.home = safe_paths.local_path(
            os.environ.get("LANTERN_HOME", base / "data"), missing=True
        )
        self.home.mkdir(parents=True, exist_ok=True)
        self._rescan_required = set()
        self._legacy_revisions = {}
        with self.db() as db:
            # An existing SQLite file can belong to another program or be an
            # interrupted copy. Never attempt a partial schema repair on startup.
            if db.execute("PRAGMA page_count").fetchone()[0]:
                required = {
                    "settings": {"key", "val"},
                    "snapshots": {"id", "root", "created", "body"},
                    "sessions": {"id", "root", "body"},
                }
                tables = {
                    name for (name,) in db.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    )
                }
                for table, fields in required.items():
                    if table not in tables or not fields.issubset(
                        row[1] for row in db.execute(f"PRAGMA table_info({table})")
                    ):
                        raise sqlite3.DatabaseError("Unrecognized Lantern database")
                return
            db.executescript("""
                BEGIN;
                CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,val TEXT);
                CREATE TABLE IF NOT EXISTS snapshots(id INTEGER PRIMARY KEY,root TEXT,created TEXT,body BLOB);
                CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY,root TEXT,body BLOB);
                CREATE INDEX IF NOT EXISTS ix_scan ON snapshots(root);
                CREATE INDEX IF NOT EXISTS ix_run ON sessions(root);
                COMMIT;
            """)

    @contextmanager
    def db(self):
        safe_paths.local_path(self.home)
        for suffix in ("", "-journal", "-shm", "-wal"):
            safe_paths.local_path(
                self.home / ("lantern.db" + suffix), root=self.home, missing=True
            )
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
            roots = []
            groups = defaultdict(list)
            for (root,) in db.execute(
                "SELECT root FROM snapshots GROUP BY root ORDER BY max(id) DESC"
            ):
                variants = groups[os.path.normcase(root)]
                if not any(_same_project(root, other) for other in variants):
                    variants.append(root)
                    roots.append(root)
            return roots

    def history(self, root):
        with self.db() as db:
            return _history_rows(db, root).fetchall()

    def get(self, id):
        with self.db() as db:
            snapshot = unpack(
                db.execute("SELECT body FROM snapshots WHERE id=?", (id,)).fetchone()[0]
            )

            snapshot["snapshot_id"] = id
            return snapshot

    def runs(self, root):
        with self.db() as db:
            rows = [_stored_run(body, i) for i, body in _history_rows(db, root, sessions=True)]
            canonical = project(root)
            for run in rows:
                key = run.get("snapshot_id")
                if run.get("revision") or not isinstance(key, int) or not 0 < key < 2**63:
                    continue
                # Recover old bindings lazily, once per stored scan. Never rewrite the DB.
                if key not in self._legacy_revisions:
                    row = db.execute("SELECT root, body FROM snapshots WHERE id=?", (key,)).fetchone()
                    try:
                        self._legacy_revisions[key] = (
                            (row[0], _revision(unpack(row[1]))) if row else None
                        )
                    except (ValueError, zlib.error, KeyError, TypeError, AttributeError):
                        self._legacy_revisions[key] = None
                binding = self._legacy_revisions[key]
                if binding and _same_project(binding[0], canonical):
                    run["revision"] = binding[1]
            return rows

    def scan(self, root, exclude, progress, cancelled):
        from .core import LONG_LINE, scan

        root = project(root)
        history = self.history(root)
        old = self.get(history[0][0]) if history and root not in self._rescan_required else None
        if self.home.is_relative_to(root):
            exclude = [*exclude, self.home.relative_to(root).as_posix()]
        target = Path(root)
        if target.suffix.lower() == ".pck" and target.is_file():
            from .pck import scan as scan_pack

            scan = scan_pack
        snapshot = scan(target, exclude, old, progress, cancelled)
        del old
        if not snapshot.get("complete", True):
            if any(LONG_LINE in r["errors"] for r in snapshot["files"].values()):
                raise safe_paths.InputLimitError(
                    "文本行超出 1 MiB，请排除后重试 / Line exceeds 1 MiB. Snapshot not saved."
                )
            raise ValueError(
                "部分文件读取失败，请重试 / Incomplete scan. Snapshot not saved."
            )
        snapshot.setdefault("_cache", {})["revision"] = _revision(snapshot, cancelled)
        snapshot["created"] = stamp()
        body = pack(snapshot, cancelled)
        if cancelled():
            raise InterruptedError()
        with self.db() as db:
            snapshot["snapshot_id"] = db.execute(
                "INSERT INTO snapshots(root,created,body) VALUES (?,?,?)",
                (root, snapshot["created"], body),
            ).lastrowid
        self._rescan_required.discard(root)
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
        approval=None,
    ):
        root = project(root)
        if not log:
            if not isinstance(approval, launch.Plan):
                raise ValueError("请先确认启动 / Review this launch first")
            approval.consume(self.home, root, snapshot, engine, enhanced, automatic)
        elif approval is not None:
            raise ValueError("导入模式无需启动 / Unexpected launch during import")
        if automatic and log:
            raise ValueError(
                "自动试玩需要启动副本 / Cannot import during automatic play"
            )
        if automatic and self.home.is_relative_to(Path(root)):
            raise ValueError("请将提灯放在工程外 / Keep Lantern outside the project")
        enhanced = enhanced or automatic
        previous = [current_run(snapshot, r) for r in self.runs(root)]
        method = "log"
        start = stamp()
        with nullcontext() if log else launch.workspace(self.home, approval) as tmp:
            code = None
            stopped = False
            capture = None
            env = children.safe_env()
            if log:
                path = launch.regular(log)
                if enhanced:
                    if not cache_log:
                        raise ValueError("请选择同局采样文件 / Choose the matching TSV")
                    cache_log = launch.regular(cache_log)
            else:
                owner = launch.directory_id(tmp)
                path = tmp / "capture.log"
                copied = None
                try:
                    if approval.method == "godot":
                        from .play import copy_project

                        copied = copy_project(approval, cancelled, progress)
                    elif approval.method == "project":
                        approval.verify_project(root, cancelled)
                except safe_paths.UnsafePath:
                    # A content mismatch can survive an incremental scan if a tool
                    # preserved both size and mtime. Only a saved scan clears this.
                    self._rescan_required.add(root)
                    raise
                if enhanced:
                    capture, env = prepare(
                        self.home, root, snapshot, previous, cancelled
                    )
                    capture_id = launch.directory_id(capture)
                    path = capture / "capture.log"
                    cache_log = capture / "cache.tsv"
                target = root
                if automatic:
                    stage(approval, capture, env, cancelled, copied)
                    target = str(approval.target)
                    method = approval.method
                if cancelled():
                    raise InterruptedError
                approval.verify()
                args = launch_args(target, snapshot, engine, path)
                if (
                    Path(args[0]) != approval.engine
                    or Path(target) != approval.target
                    or launch.directory_id(tmp) != owner
                    or (capture and launch.directory_id(capture) != capture_id)
                    or safe_paths.local_path(path, missing=True).exists()
                ):
                    raise safe_paths.UnsafePath(
                        "目标有变化，请重新确认 / Review launch again"
                    )
                console = safe_paths.local_path(tmp / "console.log", missing=True)
                with (
                    console.open("xb") as output,
                    subprocess.Popen(
                        args,
                        cwd=Path(target) if method == "godot" else Path(args[0]).parent,
                        shell=False,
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
                if launch.directory_id(tmp) != owner or (
                    capture and launch.directory_id(capture) != capture_id
                ):
                    raise safe_paths.UnsafePath(
                        "测试目录已更换 / Rehearsal directory changed"
                    )
                path = safe_paths.local_path(path, missing=True)
                if not path.exists() or not path.stat().st_size:
                    path = launch.regular(console)
                    if capture:
                        path = safe_paths.local_path(
                            capture / "console.log", missing=True
                        )
                        with (
                            safe_paths.checked_input(
                                console, limit=256 * 1024**2
                            ) as src,
                            path.open("xb") as dest,
                        ):
                            total = 0
                            while block := src.read(1024**2):
                                total += len(block)
                                if total > 256 * 1024**2:
                                    raise safe_paths.InputLimitError(
                                        "运行日志超限 / Log too large"
                                    )
                                dest.write(block)
            info = parse_log(path, snapshot, cancelled if log else lambda: False)
            if enhanced:
                info["enhanced"] = True
                if capture:
                    info["capture"] = capture.name
                try:
                    merge(
                        info, snapshot, cache_log, cancelled if log else lambda: False
                    )
                except (
                    InterruptedError,
                    safe_paths.InputLimitError,
                    safe_paths.UnsafePath,
                ):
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
                revision=_revision(snapshot),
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
        if tmp is not None and os.path.lexists(tmp):
            info["warnings"].append(
                "临时目录待清理 / Cleanup pending · " + Path(tmp).name
            )
        body = pack(info, cancelled if log else lambda: False)
        if log and cancelled():
            raise InterruptedError
        with self.db() as db:
            info["id"] = db.execute(
                "INSERT INTO sessions(root,body) VALUES (?,?)", (root, body)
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
BANK = re.compile(r"FMOD Sound System: LOADING BANK res://([^:]+\.bank)")
ANSI = re.compile(r"\x1b\[[0-9;]*m")
LOG_BYTES = 256 << 20
LOG_LINES = 2_000_000
LOG_WIDTH = 1 << 20
LOG_KEYS = 500_000
LOG_KEY_BYTES = 64 << 20


def parse_log(path, snapshot, cancelled=lambda: False):
    if cancelled():
        raise InterruptedError()
    files = snapshot["files"]
    aliases = aliases_for(snapshot)
    index = {}
    for i, p in enumerate((*files, *aliases)):
        if i % 1024 == 0 and cancelled():
            raise InterruptedError()
        folded = p.casefold()
        target = aliases.get(p, p)
        if index.setdefault(folded, target) != target:
            index[folded] = None
    for p, row in files.items():
        uid = row.get("uid")
        if uid and (
            "Duplicate UID" in row.get("errors", ()) or index.setdefault(uid, p) != p
        ):
            index[uid] = None
    resident = set()
    completed = set()
    attempts = set()
    failed = set()
    unmatched = set()
    blocked = set()
    active = set()
    overlapping = set()
    banks = set()
    keys = set()
    key_bytes = 0
    unknown = errors = bad = 0
    header = False
    for line in safe_paths.rows(
        path, cancelled, size=LOG_BYTES, count=LOG_LINES, width=LOG_WIDTH
    ):
        text = ANSI.sub("", line.decode("utf-8", "replace")).strip()
        header |= "Godot Engine v4." in text
        errors += int("ERROR:" in text or "CRASH" in text)
        bad += int("\ufffd" in text)
        if bank := BANK.fullmatch(text):
            if bank[1] in files:
                banks.add(bank[1])
            continue
        # Try one prefix only so malformed repeated starts stay linear.
        start = text.find("Completed load for: '")
        done = DONE.match(text, start) if start >= 0 else None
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
                if raw not in keys:
                    keys.add(raw)
                    key_bytes += len(raw.encode("utf8"))
                    if len(keys) > LOG_KEYS or key_bytes > LOG_KEY_BYTES:
                        raise safe_paths.InputLimitError(
                            "日志路径超限 / Too many distinct log paths"
                        )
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
                    unmatched.add(raw)
    resident -= failed
    seen = completed | resident
    warnings = []
    if failed:
        warnings.append(f"曾加载失败 / Failed at least once × {len(failed)}")
    if banks:
        warnings.append(f"独立音频包请求 / FMOD bank requests × {len(banks)}")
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
    history = defaultdict(list)
    resident = defaultdict(list)
    cached = defaultdict(list)
    attempts = defaultdict(list)
    failures = defaultdict(list)
    for run in runs:
        for path in run.get("history_seen", ()):
            history[path].append(run["id"])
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
    latest = next((r["id"] for r in runs if not r.get("historical")), None)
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
        # These are clues to review, never graph edges or current runtime evidence.
        clues = []
        if f.get("potential"):
            clues.append("potential")
        if history.get(path):
            clues.append("history")
        if reason and clues:
            reason = "retest" if "history" in clues else "potential"
        if hits:
            tags.extend(clues)
        else:
            tags[:0] = clues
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
            history=history.get(path, []),
            resident=resident.get(path, []),
            cached=cached.get(path, []),
            attempts=attempts.get(path, []),
            failed=failures.get(path, []),
            latest=latest in hits,
            confidence="limited" if f["errors"] else "standard",
        )
    stats["top"] = sorted(files, key=lambda p: files[p]["size"], reverse=True)[:50]
    return dict(snapshot, files=files, runs=runs, stats=stats)
