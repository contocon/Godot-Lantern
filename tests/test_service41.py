import pytest

from lantern import launch, service


def test_pack_legacy_and_cancel():
    import json
    import zlib

    value = {"title": "灯标" * 14000, "items": [1, 2, 3]}
    assert service.unpack(service.pack(value)) == value
    assert service.unpack(zlib.compress(json.dumps(value).encode())) == value
    with pytest.raises(InterruptedError):
        service.pack(value, lambda: True)


def test_retry_without_failed_completion(tmp_path):
    log = tmp_path / "demo.log"
    s = {"files": {"a": {}}, "aliases": {}}
    start = "Loading resource: res://a\n"
    end = "Completed load for: 'res://a'\n"
    log.write_text(start + "Failed loading resource: res://a\n" + start + end)
    result = service.parse_log(log, s)
    assert result["seen"] == result["failed"] == ["a"]
    log.write_text(start + start + end)
    assert not service.parse_log(log, s)["seen"]


def test_changed_path_and_legacy_history(tmp_path, monkeypatch):
    monkeypatch.setenv("LANTERN_HOME", str(tmp_path / "home"))
    db = service.Store()
    root = tmp_path / "demo"
    root.mkdir()
    (root / "project.godot").write_text("[application]\n")
    item = root / "a.svg"
    item.write_text("<svg/>")
    (root / "same.svg").write_text("<svg/>")
    log = tmp_path / "run.log"
    log.write_text(
        "Completed load for: 'res://a.svg'\nCompleted load for: 'res://same.svg'\n"
    )

    def scan():
        return db.scan(root, [], lambda *_: None, lambda: False)

    first = scan()
    run = db.trace(root, first, "first", "", log, lambda: False)
    item.write_text("<svg id='new'/>")
    second = scan()
    data = service.analyze(second, db.runs(root))
    assert not data["files"]["a.svg"]["latest"]
    assert not data["files"]["same.svg"]["latest"]
    assert data["files"]["same.svg"]["history"] == [run["id"]]
    assert data["runs"][0]["seen"] == []
    assert "added" not in data["runs"][0]
    assert db.runs(root)[0]["seen"] == ["a.svg", "same.svg"]
    assert run["snapshot_id"] != second["snapshot_id"]
    assert db.trace(root, second, "next", "", log, lambda: False)["added"] == 2
    with db.db() as conn:
        conn.execute(
            "INSERT INTO sessions(root,body) VALUES (?,?)",
            (
                str(root),
                service.pack(
                    {"name": "legacy", "seen": ["a.svg"], "valid": True, "warnings": []}
                ),
            ),
        )
    legacy = db.runs(root)[0]
    assert legacy["seen"] == ["a.svg"]
    historical = service.analyze(second, [legacy])
    assert historical["stats"]["observed"] == 0
    assert historical["files"]["a.svg"]["history"] == [legacy["id"]]
    service.export(historical, tmp_path / "legacy.html")
    assert "仅有历史记录，请复测" in (tmp_path / "legacy.html").read_text(encoding="utf8")


@pytest.mark.parametrize("code,stop", [(2, False), (0, True), (0, False)])
def test_pack_interruption_preserves_inputs(tmp_path, monkeypatch, code, stop, synthetic_pack):
    monkeypatch.setenv("LANTERN_HOME", str(tmp_path / "home"))
    root = synthetic_pack
    db = service.Store()
    snap = db.scan(root, [], lambda *_: None, lambda: False)
    reviewed = launch.review(db.home, root, snap, root.with_suffix(".exe"))
    sentinel = root.parent / "test-data"
    sentinel.write_bytes(b"unchanged")
    original = {p: p.read_bytes() for p in root.parent.iterdir()}

    class Fake:
        started = False

        def __init__(self, args, **kw):
            assert args[0] == str(reviewed.engine) and kw["cwd"] == root.parent
            assert not kw["shell"] and "LANTERN_TRACE_DIR" not in kw["env"]
            Fake.started = True
            self.running = stop
            self._lantern_forced = not stop and code == 0

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def terminate(self):
            self.running = False

        def poll(self):
            return None if self.running else code

        def wait(self):
            return code

    monkeypatch.setattr(service.subprocess, "Popen", Fake)
    run = db.trace(
        root,
        snap,
        "",
        str(reviewed.engine),
        "",
        lambda: Fake.started and stop,
        approval=reviewed,
    )
    assert Fake.started and not reviewed.tmp.exists()
    assert original == {p: p.read_bytes() for p in root.parent.iterdir()}
    assert any("Interrupted" in warning for warning in run["warnings"])


@pytest.mark.parametrize(
    "schema",
    [
        "CREATE TABLE drawings(id INTEGER, layer TEXT);",
        "CREATE TABLE settings(key TEXT PRIMARY KEY,val TEXT);"
        "CREATE TABLE sessions(id INTEGER PRIMARY KEY, root TEXT, body BLOB);"
        "CREATE TABLE snapshots(id INTEGER, filename TEXT);",
    ],
)
def test_unrecognized_database_is_preserved(tmp_path, monkeypatch, schema):
    import sqlite3
    from contextlib import closing

    monkeypatch.setenv("LANTERN_HOME", str(tmp_path))
    path = tmp_path / "lantern.db"
    with closing(sqlite3.connect(path)) as db:
        db.executescript(schema)
    before = path.read_bytes()
    with pytest.raises(sqlite3.DatabaseError):
        service.Store()
    assert path.read_bytes() == before
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("edited", ["main.gd", "main.tscn", "project.godot", "icon.svg.import"])
def test_version_binding_across_rescans(tmp_path, monkeypatch, edited):
    monkeypatch.setenv("LANTERN_HOME", str(tmp_path / "history"))
    db = service.Store()
    root = tmp_path / "sample"
    root.mkdir()
    for key, text in {
        "project.godot": "[application]\n",
        "main.gd": 'extends Node\nfunc _ready(): load("res://icon.svg")\n',
        "main.tscn": "[gd_scene format=3]\n",
        "icon.svg": "<svg/>",
        "icon.svg.import": "[remap]\n",
    }.items():
        (root / key).write_text(text)
    log = tmp_path / "one.log"
    log.write_text("Completed load for: 'res://icon.svg'\n")
    scan = lambda: db.scan(root, [], lambda *_: None, lambda: False)
    first = scan()
    r = db.trace(root, first, "one", "", log, lambda: False)
    r.update(
        resident=["icon.svg"], cached=["icon.svg"], completed=["icon.svg"],
        attempts=["icon.svg"], failed=["icon.svg"], bank_requests=["icon.svg"],
        first_frame={"icon.svg": 12}, sampling={"frames": 22}, unmatched=["elsewhere"],
    )
    target = root / edited
    original = target.read_bytes()
    target.touch()
    assert service.current_run(scan(), r)["first_frame"] == {"icon.svg": 12}
    target.write_bytes(original.split(b"func")[0] + b"\n")
    second = scan()
    data = service.analyze(second, [r])
    row = data["files"]["icon.svg"]
    assert row["history"] == [r["id"]] and "history" in row["tags"]
    assert all(not row[k] for k in ("runs", "failed", "attempts", "cached", "resident", "latest"))
    view = data["runs"][0]
    assert view["historical"] and not view["valid"] and not view["first_frame"]
    assert not view["unmatched"] and not view["completed"] and not view["bank_requests"]
    assert "sampling" not in view and "added" not in view
    assert data["stats"]["observed"] == data["stats"]["failed"] == 0
    assert service.current_run(second, view) == view
    assert r["first_frame"] == {"icon.svg": 12}
    target.write_bytes(original)
    assert service.current_run(scan(), r)["seen"] == ["icon.svg"]


@pytest.mark.parametrize("side", [None, "script.gd.uid", "a.svg.import"])
def test_legacy_run_uses_associated_snapshot(tmp_path, monkeypatch, side):
    monkeypatch.setenv("LANTERN_HOME", str(tmp_path / "history"))
    root = tmp_path / "sample"
    root.mkdir()
    (root / "project.godot").write_text("[application]\n")
    code = root / "script.gd"
    code.write_text('func test(): load("res://a.svg")')
    (root / "a.svg").write_text("<svg/>")
    if side:
        (root / side).write_text("uid://abc" if side.endswith(".uid") else "[remap]")
    db = service.Store()
    first = db.scan(root, [], lambda *_: None, lambda: False)
    log = tmp_path / "one.log"
    log.write_text("Completed load for: 'res://a.svg'\n")
    r = db.trace(root, first, "one", "", log, lambda: False)
    r.pop("revision")
    first.pop("_cache")
    for row in first["files"].values():
        row["_cache"].pop("sides", None)
    with db.db() as conn:
        conn.execute("UPDATE sessions SET body=?", (service.pack(r),))
        conn.execute("UPDATE snapshots SET body=?", (service.pack(first),))
    db = service.Store()
    same = db.scan(root, [], lambda *_: None, lambda: False)
    assert service.analyze(same, db.runs(root))["stats"]["observed"] == 1
    if side:
        (root / side).rename(tmp_path / "removed")
        changed = db.scan(root, [], lambda *_: None, lambda: False)
        assert service.analyze(changed, db.runs(root))["stats"]["observed"] == 0
    code.write_text("func test(): pass")
    edited = db.scan(root, [], lambda *_: None, lambda: False)
    assert service.analyze(edited, db.runs(root))["files"]["a.svg"]["history"] == [r["id"]]
    with db.db() as conn:
        assert "revision" not in service.unpack(conn.execute("SELECT body FROM sessions").fetchone()[0])
