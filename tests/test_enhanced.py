from pathlib import Path

import pytest

from lantern.enhanced import prepare
from lantern.service import Store, parse_log


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    monkeypatch.setenv("LANTERN_HOME", str(tmp_path / "home"))
    store = Store()
    log = tmp_path / "run.log"
    log.write_text(
        "Godot Engine v4.7\nLoading resource: res://a.png\nLoading resource: res://b\nResource still in use: res://b (Image)\n"
    )
    s = {"files": {"x.ctex": {}, "b": {}, "z": {}}, "aliases": {"a.png": "x.ctex"}}
    return store, s, log, tmp_path / "cache.tsv"


def test_alias_duplicate_and_incomplete_frame(inputs):
    store, s, log, p = inputs
    p.write_text(
        "1\tres://a.png\n1\t#\t1,5\t128\n2\tres://x.ctex\n2\tres://../b\n2\t#\t3.5\t0\n3\tres://z\n"
    )
    run = store.trace(
        p.parent, s, "demo", "", log, lambda: False, enhanced=True, cache_log=p
    )
    assert run["first_frame"] == {"x.ctex": 1}
    assert run["seen"] == ["b", "x.ctex"]
    assert run["sampling"]["matched"] == run["sampling"]["requests"] == 2
    assert run["sampling"]["median_us"] == 2.5
    assert run["sampling"]["rounds"] == 1
    assert store.runs(p.parent)[0] == run
    assert not any("仅尝试" in label for label in run["warnings"])


@pytest.mark.parametrize(
    "text",
    [
        "",
        "1\tres://z\n",
        "1\t#\tnan\t0\n",
        "1\tres://other\n1\t#\t1\t0\n",
        "2\t#\t1\t0\n",
    ],
)
def test_invalid_import(inputs, text):
    store, s, log, p = inputs
    p.write_text(text)
    with pytest.raises(ValueError):
        store.trace(
            p.parent, s, "demo", "", log, lambda: False, enhanced=True, cache_log=p
        )
    assert store.runs(p.parent) == []


def test_private_capture(inputs):
    store, s, _log, p = inputs
    s["files"]["../escape"] = {}
    root = str(p.parent)
    a, env = prepare(store.home, root, s, [{"attempts": ["x.ctex"]}], lambda: False)
    b, env2 = prepare(store.home, root, s, [], lambda: False)
    assert a != b and Path(env["LANTERN_TRACE_DIR"]) == a
    assert env["APPDATA"] == env2["APPDATA"]
    assert Path(env["APPDATA"]).is_relative_to(store.home)
    assert (b / "priority.txt").read_bytes() == b""
    assert (a / "priority.txt").read_text().splitlines() == [
        "res://a.png",
        "res://x.ctex",
    ]
    assert "escape" not in (a / "paths.txt").read_text()


@pytest.mark.parametrize("location", ["banks/ui.bank", "audio/音乐/ui.bank", "ui.bank"])
def test_retry_and_bank_request(inputs, location):
    _, s, log, _ = inputs
    s["files"][location] = {}
    log.write_text(f"""Loading resource: res://b
Failed loading resource: res://b
Completed load for: 'res://b'
Loading resource: res://b
Completed load for: 'res://b'
FMOD Sound System: LOADING BANK res://{location}
FMOD Sound System: LOADING BANK res://not-in-snapshot.bank
Loading resource: res://generated/a.tres
Loading resource: res://generated/a.tres
""", encoding="utf-8")
    run = parse_log(log, s)
    assert run["failed"] == run["completed"] == run["seen"] == ["b"]
    assert run["bank_requests"] == [location]
    assert run["unmatched"] == ["generated/a.tres"]
