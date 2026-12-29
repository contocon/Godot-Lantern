"""Read-only standalone Godot 4 PCK v2/v3 reader.

Format reference: godotengine/godot 4.5.1-stable, core/io/file_access_pack.cpp.
Virtual paths stay in memory. No extraction, native extensions or engine calls.
"""

from __future__ import annotations

import hashlib
import json
import re
import struct
from collections import defaultdict
from pathlib import Path

from ._parse import KINDS, TEXT, FileBudget, Reader, ReferenceBudget, normalize
from .core import (
    LONG_LINE,
    MAX_LINE,
    _check,
    _cycles,
    _native,
    _path_filter,
    _patterns,
    _signature,
)
from .safe_paths import InputLimitError, checked_input, local_path

_HEADER = struct.Struct("<4s5IQ")
_ENTRY = struct.Struct("<QQ16sI")
_LIMIT = 300_000
_NAMES = 64 << 20
_PAYLOAD = 128 << 30
_SCHEMA = 5
_UID_PATH = ".godot/uid_cache.bin"
_MAP = re.compile(r'^\s*path(?:\.[^=\s]+)?\s*=\s*"([^"]+)"')
_TYPES = {
    **KINDS,
    **dict.fromkeys(["ctex", "ctexarray", "cubemap", "ctex3d"], "Image"),
    **dict.fromkeys(["bank", "oggvorbisstr", "mp3str", "sample"], "Audio"),
    **dict.fromkeys(["import", "remap", "uid", "binary"], "Config"),
    "fontdata": "Font",
    "image": "Image",
    "dpitex": "Image",
    "ico": "Image",
    "gdc": "Script",
    "gde": "Script",
    "spskel": "Resource",
    "spatlas": "Resource",
}


def _take(stream, n):
    data = stream.read(n)
    if len(data) != n:
        raise ValueError("Truncated PCK")
    return data


def _directory(stream, length, cancelled):
    magic, version, major, minor, patch, flags, base = _HEADER.unpack(
        _take(stream, _HEADER.size)
    )
    if magic != b"GDPC" or version not in (2, 3) or major != 4:
        raise ValueError(
            "需要独立 Godot 4 PCK / Expected standalone Godot 4 PCK v2 or v3"
        )
    if flags & 1:
        raise ValueError("目录已加密 / Encrypted PCK directory")
    if flags & ~3:
        raise ValueError("Unsupported PCK flags or sparse pack")
    header_end = 96 if version == 2 else 104
    directory = 96 if version == 2 else int.from_bytes(_take(stream, 8), "little")
    if not (header_end <= directory <= length - 4) or base > length:
        raise ValueError("Invalid PCK directory or file base")
    stream.seek(directory)
    count = int.from_bytes(_take(stream, 4), "little")
    if count > _LIMIT:
        raise InputLimitError(f"PCK 索引项过多 / PCK index limit: {_LIMIT}")
    if count > (length - directory - 4) // 41:
        raise ValueError("Truncated PCK index")
    stage = {}
    removed = set()
    names = set()
    name_bytes = total = 0
    for _ in range(count):
        _check(cancelled)
        n = int.from_bytes(_take(stream, 4), "little")
        name_bytes += n
        if not 0 < n <= 32768 or name_bytes > _NAMES:
            raise InputLimitError(
                f"PCK 路径超限 / PCK names: 1–32768 bytes each, {_NAMES} total"
            )
        key = (
            _take(stream, n)
            .rstrip(b"\0")
            .decode("utf-8")
            .removeprefix("res://")
            .replace("\\", "/")
        )
        if not key or normalize(key) != key or key.casefold() in names:
            raise ValueError("Unsafe or duplicate PCK path")
        names.add(key.casefold())
        off, size, checksum, file_flags = _ENTRY.unpack(_take(stream, _ENTRY.size))
        if file_flags & ~3:
            raise ValueError("Unknown PCK entry flags")
        if file_flags & 2:
            if size or file_flags != 2 or base + off > length:
                raise ValueError("Invalid PCK removal record")
            removed.add(key)
            continue
        total += size
        if key == _UID_PATH:
            total += size  # extra pass decoding the UID index
        if total > _PAYLOAD:
            raise InputLimitError(f"PCK 过大 / PCK read budget: {_PAYLOAD} bytes")
        stage[key] = (base + off, size, checksum.hex(), file_flags)
    end = stream.tell()
    previous_end = 0
    for off, size, _, _ in sorted(stage.values()):
        _check(cancelled)
        if not size and header_end <= off <= length and not directory < off < end:
            continue
        if (
            off < previous_end
            or off + size > length
            or off < header_end
            or (off < end and off + size > directory)
        ):
            raise ValueError("Overlapping or out-of-range PCK data")
        previous_end = off + size
    return version, f"{major}.{minor}.{patch}", count, stage, removed


def _inspect(stream, key, entry, signature, old, cancelled, budget):
    refs = FileBudget(budget)
    offset, size, _, flags = entry
    ext = key.rsplit(".", 1)[-1].lower()
    kind = _TYPES.get(ext, "Other")
    cache = old.get("_cache", {})
    hit = cache.get("signature") == signature and bool(old.get("hash"))
    placeholder = size == 0 or (size <= 1 and kind == "Script")
    if hit:
        refs.restore(cache)
        digest = old["hash"]
    else:
        reader = Reader(key, ext, refs)
        if placeholder:
            reader.errors.add("Empty or export placeholder")
        if flags & 1:
            reader.errors.add("Encrypted entry")
            digest = ""
        else:
            stream.seek(offset)
            digest = _read(stream, size, reader, cancelled, budget)
        if ext not in TEXT | {"import", "remap", "uid"} and kind not in {
            "Image",
            "Audio",
            "Font",
        }:
            reader.errors.add("Opaque format; dependencies unknown")
        if ext in {"import", "remap"} and not reader.paths:
            reader.errors.add("No explicit import mapping")
        cache = reader.result()
        if flags & 1:
            cache["errors"] = ["Encrypted entry"]
        cache["signature"] = signature
    return {
        "size": size,
        "mtime": 0,
        "kind": kind,
        "uid": cache["uid"],
        "hash": digest,
        "deps": [],
        "refs": [],
        "reachable": False,
        "cycle": False,
        "errors": list(cache["errors"]),
        "duplicate": "",
        "_cache": cache,
        "placeholder": placeholder,
    }, hit


def _read(stream, size, reader, cancelled, budget):
    """Read exactly one index span. Never consume the beginning of the next file."""
    digest = hashlib.sha256()
    ext = reader.ext
    text = ext in TEXT or ext in {"import", "remap", "uid"}
    doc = bytearray() if ext in {"json", "gltf"} and size <= MAX_LINE else None
    left = size
    skipping = False
    lines = 0
    while left:
        _check(cancelled)
        n = min(left, MAX_LINE + 1 if text else MAX_LINE)
        chunk = stream.readline(n) if text else stream.read(n)
        if not chunk:
            raise ValueError("Truncated PCK payload")
        digest.update(chunk)
        left -= len(chunk)
        if not text:
            continue
        lines += 1
        if lines == 4096:
            budget.charge_lines(lines)
            lines = 0
        if doc is not None:
            doc.extend(chunk)
        if skipping or len(chunk) > MAX_LINE:
            reader.errors.add(LONG_LINE)
            skipping = not chunk.endswith(b"\n")
            continue
        try:
            line = chunk.decode("utf-8-sig")
        except UnicodeDecodeError:
            reader.errors.add("Invalid UTF-8")
            continue
        if not left:
            line = line.rstrip("\0")
        if "\0" in line:
            reader.errors.add("Binary data in text")
        elif ext in {"import", "remap", "uid"}:
            reader.sidecar(line, ext)
            if match := _MAP.match(line):
                reader.add(match[1])
        else:
            reader.line(line)
    if lines:
        budget.charge_lines(lines)
    if doc is not None:
        try:
            json.loads(doc)
        except (ValueError, RecursionError):
            reader.errors.add("Invalid or deeply nested JSON")
    return digest.hexdigest()


def _uids(stream, entry, cancelled):
    # Godot 4.x resource_uid.cpp stores signed 64-bit IDs in a base-34 alphabet.
    off, size, _, flags = entry
    if flags:
        return {}
    if size > _NAMES:
        raise InputLimitError(f"PCK UID index limit: {_NAMES} bytes")
    if size < 4:
        raise ValueError("UID index size")
    stream.seek(off)
    end = off + size
    count = int.from_bytes(_take(stream, 4), "little")
    if count > _LIMIT:
        raise InputLimitError(f"PCK UID index limit: {_LIMIT} records")
    ids = {}
    alphabet = "abcdefghijklmnopqrstuvwxy012345678"
    for _ in range(count):
        _check(cancelled)
        if stream.tell() + 12 > end:
            raise ValueError("UID record overrun")
        value, n = struct.unpack("<qI", _take(stream, 12))
        if not 0 < n <= 32768 or stream.tell() + n > end or value < 0:
            raise ValueError("UID record size")
        raw = _take(stream, n).decode("utf-8")
        key = normalize(raw)
        if not key or key != raw.removeprefix("res://") or key in ids:
            raise ValueError("Unsafe or duplicate UID cache path")
        code = ""
        while value or not code:
            value, index = divmod(value, len(alphabet))
            code = alphabet[index] + code
        ids[key] = "uid://" + code
    return ids


def _resolve(files, skipped, warnings, cancelled, ids):
    """Resolve logical requests to exported entries. Keep sidecars visible."""
    aliases = {}
    folded = defaultdict(list)
    for key in files:
        _check(cancelled)
        folded[key.casefold()].append(key)
    for key, row in files.items():
        _check(cancelled)
        if not key.lower().endswith((".import", ".uid", ".remap")):
            continue
        source = key.rsplit(".", 1)[0]
        targets = [p for p, _ in row["_cache"]["paths"] if p in files]
        uid = row["uid"]
        row["uid"] = ""
        if len(targets) > 1:
            if source in aliases:
                raise ValueError("Conflicting PCK import variants")
            row["errors"].append("Multiple import variants")
            skipped.add(source)
        elif targets:
            if aliases.setdefault(source, targets[0]) != targets[0]:
                raise ValueError("Conflicting PCK import mapping")
        elif source not in files and not key.lower().endswith(".uid"):
            skipped.add(source)
        if uid:
            target = aliases.get(source, source)
            if target in files:
                if files[target]["uid"] not in ("", uid):
                    row["errors"].append("Conflicting sidecar UID")
                else:
                    files[target]["uid"] = uid
                    row["uid"] = ""
    for source in aliases:
        if source not in files:
            if source.casefold() in folded:
                raise ValueError("Ambiguous PCK alias")
            folded[source.casefold()].append(source)
    for source, uid in ids.items():
        _check(cancelled)
        key = aliases.get(source, source)
        if key in files:
            if files[key]["uid"] in ("", uid):
                files[key]["uid"] = uid
            else:
                files[key]["errors"].append("Conflicting UID cache")
    by_uid = defaultdict(list)
    for key, row in files.items():
        if row["uid"]:
            by_uid[row["uid"]].append(key)
    for paths in by_uid.values():
        if len(paths) > 1:
            for key in paths:
                files[key]["errors"].append("Duplicate UID")
    missing = defaultdict(list)
    external = defaultdict(list)
    roots = set()
    for key, row in files.items():
        _check(cancelled)
        deps = set()
        errors = set(row["errors"])
        entries = {tuple(v) for v in row["_cache"]["entries"]}
        for path, uid in row["_cache"]["paths"]:
            target = aliases.get(path, path)
            if path and target not in files and path not in skipped:
                choices = folded.get(path.casefold(), [])
                if len(choices) == 1:
                    target = aliases.get(choices[0], choices[0])
                    errors.add("Path case mismatch")
                elif choices:
                    errors.add("Ambiguous path case")
                    continue
            if uid:
                candidates = by_uid.get(uid, [])
                if len(candidates) == 1:
                    if path and candidates[0] != target:
                        errors.add("UID overrides stale path")
                    target = candidates[0]
                elif len(candidates) > 1:
                    errors.add("Ambiguous UID")
                elif target not in files:
                    errors.add("Unresolved UID")
            if target in files:
                deps.add(target)
                if (path, uid) in entries:
                    roots.add(target)
            elif path in skipped:
                errors.add("Excluded or unresolved remap")
            elif path and key.lower().endswith(".gdextension"):
                external[path].append(key)
                errors.add("External native library; check platform")
            elif path:
                missing[path].append(key)
                errors.add("Missing dependency")
        row["errors"] = sorted(errors)
        row["deps"] = sorted(deps)
        for dep in deps:
            files[dep]["refs"].append(key)
    if not roots:
        warnings.append("包内入口未知 / Entry point unknown")
    if external:
        warnings.append(
            f"平台扩展库路径需在包外核对 / External native libraries × {len(external)}"
        )
    if "project.godot" in files:
        files["project.godot"]["reachable"] = True
    stack = list(roots)
    while stack:
        _check(cancelled)
        row = files[stack.pop()]
        if not row["reachable"]:
            row["reachable"] = True
            stack.extend(row["deps"])
    _cycles(files, cancelled)
    return aliases, dict(missing), bool(roots), dict(external)


def scan(
    root: Path,
    exclude=(),
    previous=None,
    progress=lambda done, total: None,
    cancelled=lambda: False,
):
    root = _native(root)
    _check(cancelled)
    signature = _signature(root.stat())
    warnings = []
    patterns = _patterns(exclude)
    files = {}
    old = (previous or {}).get("files", {})
    reused = 0
    with checked_input(root) as stream:
        version, engine, count, index, removed = _directory(
            stream, signature[0], cancelled
        )
        if removed:
            warnings.append(f"Patch removals: {len(removed)}")
        exclude_key = _path_filter(patterns, cancelled)
        skipped = {key for key in index if exclude_key(key)}
        budget = ReferenceBudget()
        ids = {}
        if _UID_PATH in index and _UID_PATH not in skipped:
            ids = _uids(stream, index[_UID_PATH], cancelled)
        keys = sorted(index.keys() - skipped, key=lambda k: index[k][0])
        total = len(keys)
        progress(0, total)
        sizes = defaultdict(list)
        for key in keys:
            _check(cancelled)
            entry = index[key]
            cache_key = ["pck", _SCHEMA, signature, *entry]
            row, hit = _inspect(
                stream, key, entry, cache_key, old.get(key, {}), cancelled, budget
            )
            files[key] = row
            reused += int(hit)
            if not row["placeholder"] and row["hash"]:
                sizes[row["size"]].append(key)
            if len(files) % 32 == 0:
                progress(len(files), total)
    if signature != _signature(local_path(root).lstat()):
        raise ValueError("Package changed during scan")
    for group in sizes.values():
        _check(cancelled)
        if len(group) > 1:
            hashes = defaultdict(list)
            for key in group:
                hashes[files[key]["hash"]].append(key)
            for digest, paths in hashes.items():
                if len(paths) > 1:
                    for key in paths:
                        files[key]["duplicate"] = digest
    files = dict(sorted(files.items()))
    aliases, missing, known, external = _resolve(
        files, skipped, warnings, cancelled, ids
    )
    progress(total, total)
    _check(cancelled)
    return {
        "name": root.name,
        "complete": all(LONG_LINE not in row["errors"] for row in files.values()),
        "version": engine,
        "format": "pck",
        "pack_version": version,
        "package_size": signature[0],
        "_cache": {"package_signature": signature},
        "index_count": count,
        "entry_known": known,
        "external_refs": external,
        "files": files,
        "aliases": aliases,
        "missing": missing,
        "cache_size": 0,
        "warnings": warnings,
        "reused": reused,
    }
