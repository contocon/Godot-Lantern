from pathlib import Path

import pytest

from lantern import launch, play, service
from lantern.enhanced import profile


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
    assert data["files"]["same.svg"]["latest"]
    assert data["runs"][0]["seen"] == ["same.svg"]
    assert "added" not in data["runs"][0]
    assert db.runs(root)[0]["seen"] == ["a.svg", "same.svg"]
    assert run["snapshot_id"] != second["snapshot_id"]
    assert db.trace(root, second, "next", "", log, lambda: False)["added"] == 1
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
    assert service.analyze(second, [legacy])["stats"]["observed"] == 0


def test_replace_save_and_rollback(tmp_path, monkeypatch):
    home = tmp_path / "app"
    root = "fixture"
    folder = profile(home, root)
    folder.mkdir(parents=True)
    state = folder / "local-save"

    def save(num):
        session = tmp_path / str(num)
        g = session / "play" / "SAVE"
        g.mkdir(parents=True)
        (g / f"{num}.save").write_text(str(num))
        play.keep_state(home, root, session)

    save(1)
    save(2)
    assert [p.name for p in state.iterdir()] == ["2.save"]
    rename = Path.rename

    def fail(self, target):
        if target == state and self.name == "SAVE":
            raise PermissionError("locked")
        return rename(self, target)

    monkeypatch.setattr(Path, "rename", fail)
    with pytest.raises(PermissionError):
        save(3)
    assert (state / "2.save").read_text() == "2"


@pytest.mark.parametrize("code,stop", [(2, False), (0, True), (0, False)])
def test_abort_preserves_state(tmp_path, monkeypatch, code, stop, synthetic_sts):
    monkeypatch.setenv("LANTERN_HOME", str(tmp_path / "home"))
    root = synthetic_sts
    db = service.Store()
    snap = db.scan(root, [], lambda *_: None, lambda: False)
    reviewed = launch.review(
        db.home, root, snap, root.with_suffix(".exe"), automatic=True
    )

    def staged(*args):
        assert args[-1] is reviewed
        reviewed.target.parent.mkdir()
        reviewed.target.write_bytes(root.read_bytes())
        reviewed.executable.write_bytes(reviewed.engine.read_bytes())
        return str(reviewed.target), str(reviewed.executable), "sts2"

    monkeypatch.setattr(service, "stage", staged)
    monkeypatch.setattr(
        service, "keep_state", lambda *a: pytest.fail("unexpected save")
    )

    class Fake:
        started = False

        def __init__(self, *args, **kw):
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
        automatic=True,
        approval=reviewed,
    )
    assert Fake.started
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
