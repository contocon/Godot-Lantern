"""A3/A6. All inputs are synthetic, including junctions and the PCK directory."""

import os
import struct
import subprocess
from pathlib import Path

import pytest
from test_pck import write

from lantern import _parse, core, enhanced, pck, safe_paths, service
from lantern.safe_paths import InputLimitError, UnsafePath, local_path


def link_dir(link, directory):
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(directory), str(link))
    else:
        link.symlink_to(directory, target_is_directory=True)


def scan(store, target):
    return store.scan(target, [], lambda *_: None, lambda: False)


@pytest.fixture
def demo(tmp_path, monkeypatch):
    monkeypatch.setenv("LANTERN_HOME", str(tmp_path / "提灯 数据"))
    root = tmp_path / "静态 工程"
    root.mkdir()
    (root / "project.godot").write_bytes(b"[application]\n")
    (root / "灯 标.svg").write_bytes(b"<svg/>")
    log = tmp_path / "会话 1.log"
    log.write_text(
        "Godot Engine v4.7\nCompleted load for: 'res://灯 标.svg'\n", encoding="utf8"
    )
    tsv = tmp_path / "缓存 1.tsv"
    tsv.write_text("1\tres://灯 标.svg\n1\t#\t1\t0\n", encoding="utf8")
    return service.Store(), root, log, tsv


def test_static_project_package_and_capture_start_nothing(demo, monkeypatch):
    store, root, log, tsv = demo
    package = write(root.parent / "灯 标.pck", [("res://灯 标.svg", b"<svg/>", 0)])
    package.with_suffix(".exe").write_bytes(b"marker")
    inputs = [log, tsv, package, package.with_suffix(".exe"), *root.iterdir()]
    original = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in inputs}

    def unexpected(*args, **kwargs):
        pytest.fail("Static operation attempted to launch a process")

    monkeypatch.setattr(subprocess, "Popen", unexpected)
    for target in (root / "project.godot", package):
        snapshot = scan(store, target)
        run = store.trace(
            target,
            snapshot,
            "local",
            "",
            log,
            lambda: False,
            enhanced=True,
            cache_log=tsv,
        )
        assert run["seen"] == run["cached"] == ["灯 标.svg"]
        assert store.get(store.history(target)[0][0]) == snapshot
    assert {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in inputs} == original


def test_paths_checked_before_metadata_access(tmp_path, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Unsafe path reached the filesystem")

    with monkeypatch.context() as guard:
        guard.setattr(Path, "lstat", unexpected)
        for path in (
            "//invalid.example/share/file",
            r"\\?\UNC\invalid.example\share",
            r"\\.\device",
            r"D:relative",
            "hidden:stream",
            "sub/../item",
            "nul.txt",
            "nested./a",
            "a\x00name",
        ):
            with pytest.raises(UnsafePath):
                local_path(path, missing=True)
        with pytest.raises(UnsafePath):
            local_path(tmp_path.parent / "other", root=tmp_path, missing=True)
    assert local_path(tmp_path / "灯 标", root=tmp_path, missing=True).name == "灯 标"
    assert _parse.normalize("res://灯 标/abc.svg") == "灯 标/abc.svg"
    assert _parse.normalize("../灯 标.svg", "docs") == "灯 标.svg"
    for path in ("res://../a", "res://dir/C:/a", "res://nul.cfg", "res:///unc"):
        assert _parse.normalize(path) is None


def test_linked_parents_and_writable_sidecars(demo):
    store, root, log, tsv = demo
    snapshot = scan(store, root)
    link = root.parent / "linked"
    link_dir(link, root)
    with pytest.raises(UnsafePath):
        scan(store, link / "project.godot")
    redirected = root.parent / "outside"
    redirected.mkdir()
    moved = redirected / log.name
    log.rename(moved)
    tsv.rename(redirected / tsv.name)
    package = write(redirected / "marker.pck", [("a.txt", b"a", 0)])
    sentinel = redirected / "keep.txt"
    sentinel.write_bytes(b"keep")
    for name in ("traces", "profiles"):
        link_dir(store.home / name, redirected)
    alias = store.home / "traces"
    with pytest.raises(UnsafePath):
        pck.scan(alias / package.name)
    with pytest.raises(UnsafePath):
        service.parse_log(alias / log.name, snapshot)
    with pytest.raises(UnsafePath):
        enhanced.merge({}, snapshot, alias / tsv.name, lambda: False)
    with pytest.raises(UnsafePath):
        enhanced.prepare(store.home, root, snapshot, [], lambda: False)
    assert {p.name for p in redirected.iterdir()} == {
        "keep.txt",
        "marker.pck",
        log.name,
        tsv.name,
    }
    assert not store.runs(root)
    (store.home / "lantern.db-journal").hardlink_to(sentinel)
    with pytest.raises(UnsafePath):
        store.history(root)
    assert sentinel.read_bytes() == b"keep"


def test_parent_redirected_between_index_and_read(demo, monkeypatch):
    store, root, _, _ = demo
    folder = root / "nested"
    folder.mkdir()
    item = folder / "file.gd"
    item.write_bytes(b"pass")
    previous = scan(store, root)
    item.write_bytes(b"changed")
    outside = root.parent / "outside"
    outside.mkdir()
    marker = outside / item.name
    marker.write_bytes(b"marker")
    read = core._read

    def switch(path, *args):
        if path.name == item.name:
            folder.rename(root / "moved")
            link_dir(folder, outside)
        return read(path, *args)

    monkeypatch.setattr(core, "_read", switch)
    with pytest.raises(UnsafePath):
        scan(store, root)
    assert marker.read_bytes() == b"marker"
    assert store.get(store.history(root)[0][0]) == previous


def test_input_handle_rechecked_before_first_byte(tmp_path, monkeypatch):
    src = tmp_path / "source"
    other = tmp_path / "other"
    src.write_bytes(b"1")
    other.write_bytes(b"2")
    original = Path.open

    def swapped(path, *args, **kwargs):
        return original(other if path == src else path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", swapped)
    with pytest.raises(UnsafePath), safe_paths.checked_input(src):
        pytest.fail("File identity substitution accepted")


@pytest.mark.parametrize("fmt", [2, 3])
def test_pck_index_rejects_overlap_and_duplicate_records(demo, fmt):
    store, root, _, _ = demo
    target = root.parent / "demo.pck"
    items = [("first.cfg", b"x=1", 0), ("second.cfg", b"y=2", 0)]
    original = write(target, items, fmt).read_bytes()
    snap = scan(store, target)
    directory = 96 if fmt == 2 else struct.unpack_from("<Q", original, 32)[0]
    record = directory + 4
    first = record + 4 + struct.unpack_from("<I", original, record)[0]
    second = first + 36 + 4 + struct.unpack_from("<I", original, first + 36)[0]
    corrupt = [
        (record, "<I", 0),
        (first, "<Q", len(original)),
        (second, "<Q", 1),
        (first + 8, "<Q", len(original)),
        (directory, "<I", 300_001),
    ]
    if fmt == 3:
        corrupt.append((32, "<Q", 48))
    for pos, code, value in corrupt:
        data = bytearray(original)
        struct.pack_into(code, data, pos, value)
        target.write_bytes(data)
        with pytest.raises(ValueError):
            scan(store, target)
    for name in ("first.cfg", "FIRST.cfg", "res://first.cfg", "dir/../first.cfg"):
        write(target, [items[0], (name, b"", 2)], fmt)
        with pytest.raises(ValueError):
            scan(store, target)
    assert len(store.history(target)) == 1
    assert store.get(snap["snapshot_id"]) == snap


def test_conflicting_aliases_fail_closed(demo):
    store, root, _, _ = demo
    target = root.parent / "demo.pck"
    write(
        target,
        [
            ("slot.remap", b'path="res://one.res"', 0),
            ("slot.import", b'path="res://two.res"', 0),
            ("one.res", b"one", 0),
            ("two.res", b"two", 0),
        ],
    )
    with pytest.raises(ValueError, match="Conflicting"):
        scan(store, target)
    for key in ("a.svg", "b.svg"):
        (root / key).touch()
        (root / (key + ".import")).write_bytes(b'path="res://.godot/imported/x.ctex"')
    with pytest.raises(ValueError, match="Ambiguous"):
        scan(store, root)
    assert not store.history(root) and not store.history(target)


@pytest.mark.parametrize(
    "module,limit",
    [
        (core, "MAX_ENTRIES"),
        (core, "MAX_NAME_BYTES"),
        (core, "MAX_SOURCE_BYTES"),
        (_parse, "SCAN_LINES"),
        (pck, "_LIMIT"),
        (pck, "_NAMES"),
        (pck, "_PAYLOAD"),
    ],
)
def test_project_budgets_preserve_snapshots(demo, monkeypatch, module, limit):
    store, root, _, _ = demo
    if module is pck:
        target = write(root.parent / "demo.pck", [("a", b"a", 0), ("b", b"b", 0)])
    else:
        target = root
    before = scan(store, target)
    if module is _parse:
        (root / "two.cfg").write_bytes(b"\n\n")
    monkeypatch.setattr(module, limit, 1)
    with pytest.raises(InputLimitError):
        scan(store, target)
    assert len(store.history(target)) == 1
    assert store.get(before["snapshot_id"]) == before


@pytest.mark.parametrize("packed", [True, False])
def test_oversize_source_line_not_committed(demo, monkeypatch, packed):
    store, root, _, _ = demo
    if packed:
        root = write(root.parent / "demo.pck", [("example.cfg", b"row" * 9, 0)])
    monkeypatch.setattr(pck if packed else core, "MAX_LINE", 8)
    with pytest.raises(InputLimitError):
        scan(store, root)
    assert not store.history(root)


@pytest.mark.parametrize(
    "module,limit",
    [
        (service, "LOG_BYTES"),
        (service, "LOG_LINES"),
        (service, "LOG_WIDTH"),
        (service, "LOG_KEY_BYTES"),
        (enhanced, "TSV_BYTES"),
        (enhanced, "TSV_LINES"),
        (enhanced, "TSV_WIDTH"),
    ],
)
def test_import_budgets_leave_existing_session(demo, monkeypatch, module, limit):
    store, root, log, tsv = demo
    snap = scan(store, root)

    def read():
        return store.trace(
            root, snap, "session", "", log, lambda: False, enhanced=True, cache_log=tsv
        )

    previous = read()
    monkeypatch.setattr(module, limit, 1)
    with pytest.raises(InputLimitError):
        read()
    assert store.runs(root) == [previous]


def test_cancelled_import_no_partial_results(demo):
    store, root, log, tsv = demo
    snap = scan(store, root)
    with pytest.raises(InterruptedError):
        store.trace(root, snap, "", "", log, lambda: True)
    info = service.parse_log(log, snap)
    checks = iter([False, False, True])
    with pytest.raises(InterruptedError):
        enhanced.merge(info, snap, tsv, lambda: next(checks, True))
    assert "sampling" not in info
    assert not store.runs(root)


def test_failed_file_read_does_not_replace_last_snapshot(demo, monkeypatch):
    store, root, _, _ = demo
    before = scan(store, root)
    item = root / "灯 标.svg"
    item.write_bytes(b"<svg id='new'/>")
    real_open = Path.open

    def denied(path, *args, **kwargs):
        if path.name == item.name:
            raise PermissionError("hidden details")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", denied)
    with pytest.raises(ValueError, match="Incomplete scan"):
        scan(store, root)
    assert len(store.history(root)) == 1
    assert store.get(before["snapshot_id"]) == before


def test_history_record_bounds_and_legacy(demo, monkeypatch):
    store, root, _, _ = demo
    previous = scan(store, root)
    compressed = service.pack({"data": "x" * 1000})
    with monkeypatch.context() as guard:
        guard.setattr(service, "HISTORY_BYTES", 100)
        with pytest.raises(InputLimitError):
            service.unpack(compressed)
        with pytest.raises(InputLimitError):
            service.pack(previous)
    with pytest.raises(ValueError, match="Invalid history record"):
        service.unpack(compressed[:-2])
    assert store.get(previous["snapshot_id"]) == previous


def test_log_path_limit_and_conflicting_legacy_uid(demo, monkeypatch):
    store, root, log, _ = demo
    snapshot = scan(store, root)
    for row in snapshot["files"].values():
        row["uid"] = "uid://abc"
    log.write_text("Completed load for: 'uid://abc'\n")
    assert service.parse_log(log, snapshot)["seen"] == []
    log.write_text(
        "Loading resource: res://project.godot\nLoading resource: res://灯 标.svg\n",
        encoding="utf8",
    )
    monkeypatch.setattr(service, "LOG_KEYS", 1)
    with pytest.raises(InputLimitError):
        service.parse_log(log, snapshot)
    assert store.runs(root) == []
