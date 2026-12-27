import csv
import json
import os
from pathlib import Path

import pytest

from lantern.service import Store, analyze, export, parse_log


@pytest.fixture
def sample(tmp_path, monkeypatch):
    monkeypatch.setenv("LANTERN_HOME", str(tmp_path / "history"))
    root = tmp_path / "demo"
    root.mkdir()
    (root / "project.godot").write_text(
        '[application]\nconfig/name="<script>"\nrun/main_scene="res://a.tscn"\n',
        encoding="utf-8",
    )
    (root / "a.tscn").write_text(
        '[gd_scene format=3]\n[ext_resource path="res://missing.tres"]\n'
    )
    for name in ["灯 +1.svg", "=danger.svg"]:
        (root / name).write_text("<svg/>")
    store = Store()
    snapshot = store.scan(root, [], lambda *_: None, lambda: False)
    return root, store, snapshot


def test_runtime(sample, tmp_path):
    root, store, s = sample
    log = tmp_path / "run.log"
    log.write_text(
        """Godot Engine v4.7
Loading resource: res://a.tscn remapped: res://a.tscn
Completed load for: 'res://灯 +1.svg' remapped 'res://灯 +1.svg' at thread -1
Completed load for: 'res://灯 +1.svg' remapped 'res://灯 +1.svg' at thread -1
Failed loading resource: res://=danger.svg
Completed load for: 'res://=danger.svg' remapped 'res://=danger.svg' at thread -1
""",
        encoding="utf8",
    )
    r = store.trace(root, s, "A", "", log, lambda: False)
    assert r["seen"] == ["灯 +1.svg"] and r["failed"] == ["=danger.svg"]
    log.write_text("Loading resource: res://a.tscn\n")
    assert not store.trace(root, s, "B", "", log, lambda: False)["valid"]
    data = analyze(s, Store().runs(root))
    assert data["stats"]["saved"] == 6 and data["stats"]["observed"] == 1
    assert not data["files"]["灯 +1.svg"]["latest"]
    assert "dynamic" in data["files"]["灯 +1.svg"]["tags"]
    assert Store().runs(tmp_path) == []
    assert store.get(store.history(root)[0][0]) == s
    assert store.recent() == [str(root.resolve())]
    assert "tags" not in s["files"]["a.tscn"]


def test_mapping(sample, tmp_path):
    _, _, s = sample
    s["aliases"][".godot/imported/x.ctex"] = "灯 +1.svg"
    s["files"]["a.tscn"]["uid"] = "uid://a"
    log = tmp_path / "run.log"
    log.write_text(
        "Completed load for: 'res://.godot/imported/x.ctex'\nCompleted load for: 'uid://a'\n"
    )
    assert parse_log(log, s)["seen"] == ["a.tscn", "灯 +1.svg"]


def test_export(sample, tmp_path):
    root, db, s = sample
    d = analyze(s, [])
    for ext in [".html", ".csv", ".json"]:
        path = tmp_path / ("report" + ext)
        export(d, path)
        text = path.read_text(encoding="utf-8-sig")
        assert str(root) not in text and "_cache" not in text and "灯 +1.svg" in text
        if ext == ".html":
            assert "<script>" not in text and "&lt;script&gt;" in text
        if ext == ".csv":
            rows = list(csv.reader(text.splitlines()))
            assert len(set(map(len, rows))) == 1
            assert any(row[0] == "'=danger.svg" for row in rows)
        if ext == ".json":
            assert json.loads(text)["missing"] == {"missing.tres": ["a.tscn"]}
    with pytest.raises(InterruptedError):
        db.scan(root, [], lambda *_: None, lambda: True)
    assert len(db.history(root)) == 1


def test_beacon():
    from lantern.core import scan

    s = scan(
        Path(__file__).resolve().parents[1] / "examples/beacon",
        [],
        None,
        lambda *_: None,
        lambda: False,
    )
    assert not s["missing"]
    assert not s["files"]["灯 标 +01.svg"]["refs"]
    assert "main.gd" in s["files"]["identity.tres"]["refs"]
    assert "settings.cfg" in s["files"]["silent.wav"]["refs"]


def test_relative_home_and_uid_preserved():
    from lantern.reports import clean

    paths = ["ui/1/home/a.gd", "ui/1/home/b.gd", "uid://xyz"]
    assert clean(paths) == paths
    assert clean(r"C:\Users\private\file") == "[local]"


@pytest.mark.skipif(os.name != "nt", reason="Windows spelling aliases")
def test_windows_project_spelling(sample, tmp_path):
    root, store, snapshot = sample
    variant = root.with_name("DEMO")
    if not variant.exists():
        pytest.skip("case-sensitive volume")
    assert variant.samefile(root)
    log = tmp_path / "case.log"
    log.write_text("Completed load for: 'res://a.tscn'\n", encoding="utf8")
    run = store.trace(root, snapshot, "first", "", log, lambda: False)
    assert store.history(variant) == store.history(root)
    assert store.runs(variant / "project.godot") == [run]
    # Existing releases used the exact spelling supplied to the file picker.
    with store.db() as db:
        db.execute("UPDATE sessions SET root=?", (str(variant),))
        db.execute("UPDATE snapshots SET root=?", (str(variant),))
    second = store.scan(root, [], lambda *_: None, lambda: False)
    assert [i for i, _ in store.history(variant)] == [
        second["snapshot_id"], snapshot["snapshot_id"]
    ]
    assert store.runs(root) == store.runs(variant) == [run]
    assert store.recent() == [str(root.resolve())]
    with store.db() as db:
        assert db.execute("SELECT root FROM sessions").fetchone()[0] == str(variant)


def test_distinct_projects_keep_separate_histories(sample, tmp_path):
    root, store, snap = sample
    other = tmp_path / "other" / root.name
    other.mkdir(parents=True)
    (other / "project.godot").write_text("[application]\n", encoding="utf8")
    second = store.scan(other, [], lambda *_: None, lambda: False)
    assert len(store.recent()) == 2
    assert store.history(root)[0][0] == snap["snapshot_id"]
    assert store.history(other)[0][0] == second["snapshot_id"]
    assert len(store.history(root)) == len(store.history(other)) == 1
