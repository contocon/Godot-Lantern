"""Read-only scanner. No Godot invocation, dynamic imports or project writes."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from collections import Counter, defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from fnmatch import fnmatchcase, translate
from pathlib import Path

from . import dynamic
from ._parse import KINDS, REF, TEXT, FileBudget, Reader, ReferenceBudget, clean_line
from .safe_paths import InputLimitError, UnsafePath, checked_input, local_path
from .safe_paths import linked as _linked

SKIP = {
    ".git",
    ".hg",
    ".svn",
    ".godot",
    ".import",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".idea",
    ".vscode",
    ".lantern",
    ".lantern-cache",
    ".mono",
    "build",
    "dist",
    "out",
    "exports",
    "export",
    "node_modules",
    "bin",
    "obj",
}
MAX_LINE = 1024 * 1024
MAX_ENTRIES = 300_000
MAX_NAME_BYTES = 64 << 20
MAX_SOURCE_BYTES = 128 << 30
CACHE_VERSION = 6
LONG_LINE = "Line over 1 MiB skipped"


def _check(cancelled):
    if cancelled():
        raise InterruptedError("Scan cancelled")


def _native(root):
    path = str(local_path(root))
    if os.name == "nt" and not path.startswith("\\\\?\\"):
        path = "\\\\?\\" + path
    return Path(path)


def _patterns(exclude):
    return [
        x.strip()
        .replace("\\", "/")
        .removeprefix("res://")
        .removeprefix("./")
        .strip("/")
        .casefold()
        for x in exclude
        if x.strip()
    ]


def _excluded(key, patterns):
    name = key.rsplit("/", 1)[-1]
    return name in SKIP or any(
        fnmatchcase(name, p) or fnmatchcase(key, p) for p in patterns
    )


def _path_filter(patterns, cancelled, *, source=False, skipped=()):
    """Match a basename or any ancestor. Limit cached prefixes to short parents."""
    rules = [re.compile(translate(pattern)) for pattern in patterns]
    parents = {}

    def check(key):
        _check(cancelled)
        if not source and not rules:
            return False
        key = key.casefold()
        parent, _, leaf = key.rpartition("/")
        if parent not in parents:
            excluded = False
            start = 0
            for slash in re.finditer("/", key):
                _check(cancelled)
                end = slash.start()
                if matches(key, start, end):
                    excluded = True
                    break
                start = end + 1
            if len(parent) <= 512:
                if len(parents) >= 4096:
                    parents.clear()
                parents[parent] = excluded
        else:
            excluded = parents[parent]
        return excluded or matches(key, len(key) - len(leaf), len(key))

    def matches(key, start, end):
        if source and (key[start:end] in SKIP or (skipped and key[:end] in skipped)):
            return True
        for i, rule in enumerate(rules):
            if i and i % 64 == 0:
                _check(cancelled)
            if rule.fullmatch(key, start, end) or (
                start and rule.fullmatch(key, 0, end)
            ):
                return True
        return False

    return check


def _walk(root, patterns, cancelled, warnings, skipped, cache=False):
    queue = [(root, "")]
    count = name_bytes = total = 0
    while queue:
        _check(cancelled)
        folder, prefix = queue.pop()
        try:
            with os.scandir(local_path(folder, root=root)) as entries:
                for entry in entries:
                    _check(cancelled)
                    rel = prefix + entry.name
                    count += 1
                    name_bytes += len(rel.encode("utf8"))
                    if count > MAX_ENTRIES or name_bytes > MAX_NAME_BYTES:
                        raise InputLimitError(
                            f"目录索引超限 / Limit: {MAX_ENTRIES} entries, "
                            f"{MAX_NAME_BYTES} bytes of paths"
                        )
                    if not cache and _excluded(rel.casefold(), patterns):
                        continue
                    try:
                        # Windows DirEntry.stat may omit the file id and link count.
                        info = os.lstat(entry.path)
                        if _linked(info):
                            skipped.add(rel.casefold())
                            warnings.append(f"Link skipped: {rel}")
                        elif stat.S_ISDIR(info.st_mode):
                            queue.append((entry.path, rel + "/"))
                        elif stat.S_ISREG(info.st_mode):
                            if info.st_nlink > 1:
                                raise ValueError("不支持硬链接 / Linked project file")
                            # GDScript can require a second pass for global classes.
                            if not cache:
                                total += info.st_size * (
                                    2 if rel.lower().endswith(".gd") else 1
                                )
                                if total > MAX_SOURCE_BYTES:
                                    raise InputLimitError(
                                        f"工程过大 / Read budget: {MAX_SOURCE_BYTES} bytes"
                                    )
                            yield rel, info
                    except OSError:
                        skipped.add(rel.casefold())
                        warnings.append(f"Cannot stat: {rel}")
        except InterruptedError:
            raise
        except OSError:
            skipped.add(prefix.rstrip("/").casefold())
            warnings.append(f"Cannot read directory: {prefix or '.'}")


def _cache_size(root, cancelled, warnings):
    try:
        local_path(root / ".godot/imported", root=root)
    except UnsafePath:
        warnings.append("Import cache link skipped")
        return 0
    except FileNotFoundError:
        return 0
    except OSError:
        warnings.append("Import cache unavailable")
        return 0
    return sum(
        i.st_size
        for _, i in _walk(
            root / ".godot/imported", [], cancelled, warnings, set(), True
        )
    )


def _read(path, cancelled, errors, callback, digest, check_json, budget):
    """Stream even newline-free binary or malformed text, bounding parser memory."""
    with checked_input(path, limit=MAX_SOURCE_BYTES) as f:
        remaining = os.fstat(f.fileno()).st_size
        lines = 0
        skip = False
        first = True
        document = bytearray() if check_json else None
        while True:
            _check(cancelled)
            part = f.readline(MAX_LINE + 1) if callback else f.read(MAX_LINE)
            if not part:
                break
            remaining -= len(part)
            if remaining < 0:
                raise ValueError("读取期间文件变化 / Changed during scan")
            if digest:
                digest.update(part)
            if document is not None:
                if len(document) + len(part) <= MAX_LINE:
                    document.extend(part)
                else:
                    document = None
            if callback:
                lines += 1
                if lines == 4096:
                    budget.charge_lines(lines)
                    lines = 0
                if skip or len(part) > MAX_LINE:
                    errors.add(LONG_LINE)
                    skip = not part.endswith(b"\n")
                    continue
                try:
                    line = part.decode("utf-8-sig" if first else "utf-8")
                    if "\0" in line:
                        errors.add("Binary data in text")
                    else:
                        callback(line)
                except UnicodeDecodeError:
                    errors.add("Invalid UTF-8")
            first = False
        if lines:
            budget.charge_lines(lines)
        if document is not None:
            try:
                json.loads(document)
            except (ValueError, RecursionError):
                errors.add("Invalid or deeply nested JSON")


def _signature(info):
    return [info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_dev, info.st_ino]


def _verify(path, expected):
    try:
        info = local_path(path).lstat()
    except FileNotFoundError:
        raise ValueError(
            "扫描期间文件已移除，请重新扫描 / File removed during scan"
        ) from None
    if _linked(info) or not stat.S_ISREG(info.st_mode) or _signature(info) != expected:
        raise ValueError("扫描期间文件已变化，请重新扫描 / Changed during scan; rescan")


def _inspect(root, key, info, sidecars, old, cancelled, budget):
    refs = FileBudget(budget)
    ext = key.rsplit(".", 1)[-1].lower() if "." in key else ""
    kind = KINDS.get(ext, "Other")
    cache = old.get("_cache", {})
    signature = [
        CACHE_VERSION,
        _signature(info),
        [[p, _signature(i)] for p, i in sidecars],
    ]
    reusable = cache.get("signature") == signature and old.get("hash")
    if reusable:
        _verify(root / key, signature[1])
        for side, expected in signature[2]:
            _verify(root / side, expected)
        cache = cache.copy()
        refs.restore(cache)
        digest = old["hash"]
    else:
        reader = Reader(key, ext, refs)
        script = [] if ext == "gd" and info.st_size <= dynamic.MAX_TEXT else None
        inferred = []
        sides = []

        def visit(line):
            reader.line(line)
            if script is not None:
                script.append(line)

        hasher = hashlib.sha256()
        digest = ""
        if ext not in TEXT and kind not in {"Image", "Audio", "Font"}:
            reader.errors.add("Opaque format; dependencies unknown")
        try:
            _verify(root / key, signature[1])
            _read(
                root / key,
                cancelled,
                reader.errors,
                visit if ext in TEXT else None,
                hasher,
                ext in {"json", "gltf"},
                budget,
            )
            _verify(root / key, signature[1])
            digest = hasher.hexdigest()
            if ext == "gd":
                try:
                    if script is None or reader.errors.intersection(
                        {"Binary data in text", "Invalid UTF-8", LONG_LINE}
                    ):
                        raise dynamic.LimitExceeded
                    inferred = dynamic.infer("".join(script))
                    for number, paths in inferred:
                        for path in paths or [""]:
                            refs.add(key, str(number), path)
                except dynamic.LimitExceeded:
                    reader.errors.add("动态路径分析受限 / Dynamic path analysis limited")
            for side, expected in signature[2]:
                _verify(root / side, expected)
                suffix = side.rsplit(".", 1)[-1].lower()
                side_hash = hashlib.sha256()
                _read(
                    root / side,
                    cancelled,
                    reader.errors,
                    lambda line, suffix=suffix: reader.sidecar(line, suffix),
                    side_hash,
                    False,
                    budget,
                )
                _verify(root / side, expected)
                sides.append([side, side_hash.hexdigest()])
                if suffix == "uid" and not reader.uid:
                    reader.errors.add("Invalid UID sidecar")
            if sidecars:
                _verify(root / key, signature[1])
        except InterruptedError:
            raise
        except OSError:
            reader.errors.add("Read failed")
            digest = ""
        cache = reader.result()
        if inferred:
            cache["dynamic"] = [[n, paths] for n, paths in inferred]
        if sides:
            cache["sides"] = sorted(sides)
        cache["signature"] = signature
    return {
        "size": info.st_size,
        "mtime": info.st_mtime,
        "kind": kind,
        "uid": cache["uid"],
        "hash": digest,
        "errors": list(cache["errors"]),
        "deps": [],
        "refs": [],
        "reachable": False,
        "cycle": False,
        "duplicate": "",
        "_cache": cache,
    }, bool(reusable)


def _class_refs(root, files, cancelled, budget):
    classes = defaultdict(list)
    for key, row in files.items():
        if name := row["_cache"]["class"]:
            classes[name].append(key)
    if not classes:
        return {}
    stamp = hashlib.sha256(repr(sorted(classes)).encode()).hexdigest()
    mappings = {}
    for key, row in files.items():
        _check(cancelled)
        if not key.lower().endswith(".gd"):
            continue
        cache = row["_cache"]
        refs = FileBudget(budget)
        refs.restore(cache, charged=True)
        if cache.get("class_stamp") != stamp:
            used = set()

            def read_line(line, used=used, refs=refs):
                text = REF.sub("", clean_line(line, "gd")[0])
                for match in re.finditer(r"\w+", text):
                    word = match[0]
                    if word in classes and word not in used:
                        refs.add(word)
                        used.add(word)

            errors = set()
            try:
                _verify(root / key, cache["signature"][1])
                digest = hashlib.sha256()
                _read(root / key, cancelled, errors, read_line, digest, False, budget)
                _verify(root / key, cache["signature"][1])
                if row["hash"] and digest.hexdigest() != row["hash"]:
                    raise ValueError(
                        "扫描期间文件已变化，请重新扫描 / Changed during scan; rescan"
                    )
                cache.update(class_refs=sorted(used), class_stamp=stamp)
            except InterruptedError:
                raise
            except OSError:
                row["errors"].append("Cannot resolve global classes")
                continue
        else:
            for name in cache["class_refs"]:
                refs.add(name)
        for name in cache.get("class_refs", []):
            paths = classes[name]
            if len(paths) != 1:
                row["errors"].append("Ambiguous global class")
            elif key != paths[0]:
                mappings.setdefault(key, set()).add(paths[0])
    return mappings


def _graph(root, files, patterns, skipped, warnings, cancelled, budget):
    classes = _class_refs(root, files, cancelled, budget)
    excluded = _path_filter(patterns, cancelled, source=True, skipped=skipped)
    by_uid = defaultdict(list)
    by_path = {}
    aliases = {}
    for path, row in files.items():
        _check(cancelled)
        if row["uid"]:
            by_uid[row["uid"]].append(path)
        if path.casefold() in by_path and by_path[path.casefold()] != path:
            raise ValueError("文件名大小写冲突 / Ambiguous project path")
        by_path[path.casefold()] = path
        for alias in row["_cache"]["imports"]:
            if by_path.setdefault(alias.casefold(), path) != path:
                raise ValueError("资源导入路径冲突 / Ambiguous project alias")
            aliases[alias] = path
    for paths in by_uid.values():
        if len(paths) > 1:
            for path in paths:
                files[path]["errors"].append("Duplicate UID")
    missing = defaultdict(list)
    roots = {"project.godot"}
    for key, row in files.items():
        _check(cancelled)
        deps = set(classes.get(key, ()))
        errors = set(row["errors"])
        cache = row["_cache"]
        # Recheck against this inventory even if the source came from the cache.
        # Inferred alternatives never affect reachability, cycles or missing edges.
        by_line = defaultdict(dict)
        for number, paths in cache.get("dynamic", ()):
            matches = [path for path in paths if path in files]
            if not matches or len(matches) < len(paths):
                errors.add(f"第 {number} 行动态路径受限 / Dynamic path unresolved at line {number}")
            for path in matches:
                by_line[number][path] = None
        for number, matches in by_line.items():
            row.setdefault("possible_loads", []).append([number, list(matches)])
            for path in matches:
                files[path].setdefault("potential", []).append([key, number])
        entries = {tuple(e) for e in cache["entries"]}
        for path, uid in cache["paths"]:
            target = by_path.get(path.casefold())
            if uid:
                choices = by_uid.get(uid, ())
                if len(choices) == 1:
                    if path and choices[0] != target:
                        errors.add("UID overrides stale path")
                    target = choices[0]
                elif len(choices) > 1:
                    errors.add("Ambiguous UID")
                elif not target:
                    errors.add("Unresolved UID")
            if target:
                deps.add(target)
                if (path, uid) in entries:
                    roots.add(target)
                if path and target != path and target.casefold() == path.casefold():
                    errors.add("Path case mismatch")
            elif path:
                if excluded(path):
                    errors.add("Excluded or unreadable dependency")
                else:
                    missing[path].append(key)
                    errors.add("Missing dependency")
        row["deps"] = sorted(deps)
        row["errors"] = sorted(errors)
        for target in deps:
            files[target]["refs"].append(key)
    files["project.godot"]["reachable"] = True
    stack = list(roots - {"project.godot"})
    while stack:
        _check(cancelled)
        row = files[stack.pop()]
        if not row["reachable"]:
            row["reachable"] = True
            stack.extend(row["deps"])
    _cycles(files, cancelled)
    return dict(missing), aliases


def _cycles(files, cancelled):
    """Iterative Kosaraju SCCs, including self edges and disconnected components."""
    visited = set()
    order = []
    for key in files:
        if key in visited:
            continue
        stack = [(key, False)]
        while stack:
            _check(cancelled)
            v, done = stack.pop()
            if done:
                order.append(v)
            elif v not in visited:
                visited.add(v)
                stack.append((v, True))
                stack.extend((w, False) for w in files[v]["deps"] if w not in visited)
    while order:
        v = order.pop()
        if v not in visited:
            continue
        stack = [v]
        component = []
        while stack:
            _check(cancelled)
            w = stack.pop()
            if w in visited:
                visited.remove(w)
                component.append(w)
                stack.extend(files[w]["refs"])
        if len(component) > 1 or v in files[v]["deps"]:
            for w in component:
                files[w]["cycle"] = True


def scan(
    root: Path,
    exclude: list[str] = (),
    previous: dict | None = None,
    progress: Callable = lambda done, total: None,
    cancelled: Callable = lambda: False,
) -> dict:
    root = _native(root)
    if not root.is_dir():
        raise ValueError("请选择工程目录 / Project directory required")
    patterns = _patterns(exclude)
    warnings = []
    skipped = set()
    indexed = dict(_walk(root, patterns, cancelled, warnings, skipped))
    if "project.godot" not in indexed:
        raise ValueError("Cannot read project.godot")
    sides = defaultdict(list)
    sizes = defaultdict(list)
    source_names = {key.casefold(): key for key in indexed}
    if len(source_names) != len(indexed):
        raise ValueError("文件名大小写冲突 / Ambiguous project path")
    for key in sorted(indexed):
        if key.lower().endswith((".uid", ".import")):
            stem = key.rsplit(".", 1)[0]
            sides[source_names.get(stem.casefold(), stem)].append((key, indexed[key]))
        else:
            sizes[indexed[key].st_size].append(key)
    total = sum(map(len, sizes.values()))
    progress(0, total)
    files = {}
    old = (previous or {}).get("files", {})
    reused = 0
    budget = ReferenceBudget()

    def inspect(key):
        _check(cancelled)
        return _inspect(
            root,
            key,
            indexed[key],
            sides.get(key, ()),
            old.get(key, {}),
            cancelled,
            budget,
        )

    # Bound queued jobs and simultaneous reads. Cached metadata needs no I/O pool.
    keys = [key for group in sizes.values() for key in group]
    with ThreadPoolExecutor(max_workers=6) as pool:
        for start in range(0, total, 96):
            batch = keys[start : start + 96]
            mapper = pool.map if len(batch) >= 32 and not old else map
            for key, (row, hit) in zip(batch, mapper(inspect, batch)):
                files[key] = row
                reused += int(hit)
                if len(files) % 32 == 0:
                    progress(len(files), total)
    # Compare hashes only within same-size buckets. Singleton hashes support snapshot diffs.
    for group in sizes.values():
        hashes = defaultdict(list)
        for key in group:
            _check(cancelled)
            row = files[key]
            if len(group) > 1 and row["hash"]:
                hashes[row["hash"]].append(key)
        for digest, paths in hashes.items():
            if len(paths) > 1:
                for key in paths:
                    files[key]["duplicate"] = digest
    files = dict(sorted(files.items()))
    missing, aliases = _graph(
        root, files, patterns, skipped, warnings, cancelled, budget
    )
    meta = files["project.godot"]["_cache"]
    size = _cache_size(root, cancelled, warnings)
    progress(total, total)
    _check(cancelled)
    incomplete = {LONG_LINE, "Read failed", "Cannot resolve global classes"}
    return {
        "name": meta["name"] or root.name,
        "complete": all(incomplete.isdisjoint(row["errors"]) for row in files.values())
        and not any(
            w.startswith(("Cannot stat:", "Cannot read directory:")) for w in warnings
        ),
        "version": meta["version"] or "Unknown",
        "files": files,
        "missing": missing,
        "aliases": aliases,
        "warnings": warnings,
        "_cache": {"source_patterns": patterns},
        "cache_size": size,
        "reused": reused,
    }


def diff(old, new):
    before, after = old["files"], new["files"]

    def counts(rows):
        return Counter(row["kind"] for row in rows.values())

    delta = counts(after)
    delta.subtract(counts(before))

    def size(rows):
        return sum(r["size"] for r in rows.values())

    changed = sorted(
        k
        for k in before.keys() & after.keys()
        if before[k]["hash"]
        and after[k]["hash"]
        and before[k]["hash"] != after[k]["hash"]
    )
    groups = defaultdict(list)
    for path, row in after.items():
        if row["duplicate"]:
            groups[row["duplicate"]].append(path)
    duplicates = [
        paths
        for digest, paths in groups.items()
        if any(before.get(path, {}).get("duplicate") != digest for path in paths)
    ]
    missing = {}
    for path, refs in new["missing"].items():
        if added := set(refs) - set(old["missing"].get(path, ())):
            missing[path] = sorted(added)
    return {
        "added": sorted(after.keys() - before.keys()),
        "removed": sorted(before.keys() - after.keys()),
        "changed": changed,
        "size_delta": size(after) - size(before),
        "counts_delta": dict(delta),
        "new_duplicates": duplicates,
        "new_missing": missing,
    }
