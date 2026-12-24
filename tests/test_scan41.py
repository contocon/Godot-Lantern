"""Regression coverage for scanner bounds, filtering and concurrent edits."""

import pytest
from test_pck import write

from lantern import _parse, core, pck


def test_file_reference_limits(tmp_path, monkeypatch):
    project = tmp_path / "project.godot"
    project.write_text('x="res://a.svg"\ny="res://a.svg"\n')
    monkeypatch.setattr(_parse, "FILE_REFS", 1)
    assert list(core.scan(tmp_path)["missing"]) == ["a.svg"]
    project.write_text('x="res://a.svg"\ny="res://b.svg"\n')
    with pytest.raises(ValueError, match="File reference limit"):
        core.scan(tmp_path)
    project.write_text('x="res://灯.svg"', encoding="utf8")
    monkeypatch.setattr(_parse, "FILE_BYTES", 6)
    with pytest.raises(ValueError, match="File reference limit"):
        core.scan(tmp_path)


@pytest.mark.parametrize("packed", [False, True])
@pytest.mark.parametrize("field,value", [("SCAN_REFS", 1), ("SCAN_BYTES", 9)])
def test_project_reference_budget_includes_reuse(
    tmp_path, monkeypatch, packed, field, value
):
    items = [("project.godot", b'x="res://a.svg"', 0), ("x.cfg", b'x="res://b.svg"', 0)]
    if packed:
        root = write(tmp_path / "demo.pck", items)
        scan = pck.scan
    else:
        for name, data, _ in items:
            (tmp_path / name).write_bytes(data)
        root = tmp_path
        scan = core.scan
    old = scan(root)
    monkeypatch.setattr(_parse, field, value)
    for previous in (old, None):
        with pytest.raises(ValueError, match="Project reference limit"):
            scan(root, previous=previous)


def test_alias_and_class_references_share_budget(tmp_path, monkeypatch):
    (tmp_path / "project.godot").touch()
    (tmp_path / "actor.gd").write_text("class_name Actor")
    (tmp_path / "item.svg").touch()
    (tmp_path / "item.svg.import").write_text('path="res://.godot/imported/item.ctex"')
    original = core.scan(tmp_path)
    monkeypatch.setattr(_parse, "SCAN_REFS", 2)
    for previous in (original, None):
        with pytest.raises(ValueError, match="Project reference limit"):
            core.scan(tmp_path, previous=previous)


def test_cancel_filtering_and_preserve_pck_hidden_files(tmp_path, monkeypatch):
    key = "folder/" * 100 + "demo.cfg"
    demo = write(
        tmp_path / "demo.pck", [(key, b"x=1", 0), (".godot/cache.bin", b"x", 0)]
    )
    assert list(pck.scan(demo, ["folder/fold*"])["files"]) == [".godot/cache.bin"]
    calls = 0

    def cancel():
        nonlocal calls
        calls += 1
        return calls >= 12

    def no_read(*args):
        pytest.fail("Filtering should cancel before inspection")

    monkeypatch.setattr(pck, "_inspect", no_read)
    with pytest.raises(InterruptedError):
        pck.scan(demo, ["*.png"], cancelled=cancel)


def test_ancestor_filters_reuse_parent_and_match_across_separators():
    count = 0

    def cancel():
        nonlocal count
        count += 1
        return False

    check = core._path_filter(
        ["dir*file.wav"], cancel, source=True, skipped={"private/dir"}
    )
    assert not check("dir/sub/file.svg")
    first = count
    assert check("DIR/sub/file.wav")
    assert count == first + 1
    assert check("private/dir/a.png")
    assert check("abc/.git/config")


@pytest.mark.parametrize(
    "target,occurrence", [("actor.gd.uid", 1), ("item.svg.import", 1), ("actor.gd", 2)]
)
@pytest.mark.parametrize("before", [False, True])
def test_detect_edits_during_multi_pass(
    tmp_path, monkeypatch, target, occurrence, before
):
    (tmp_path / "project.godot").touch()
    (tmp_path / "actor.gd").write_text("class_name Actor")
    (tmp_path / "actor.gd.uid").write_text("uid://abc")
    (tmp_path / "item.svg").touch()
    (tmp_path / "item.svg.import").write_text('path="res://.godot/imported/item.ctex"')
    original = core._read
    calls = 0

    def mutate(path, *args):
        nonlocal calls
        if path.name == target:
            calls += 1
            if calls == occurrence:
                if before:
                    path.write_text("old content replaced")
                original(path, *args)
                if not before:
                    path.write_text("old content replaced")
                return
        original(path, *args)

    monkeypatch.setattr(core, "_read", mutate)
    with pytest.raises(ValueError, match="Changed during scan"):
        core.scan(tmp_path)
