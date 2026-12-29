import hashlib
import os

import pytest

from lantern import enhanced, launch, service
from lantern.observe import instrument_copy, wrap_loads


def wrap(code):
    return wrap_loads(code, "LanternProbe")


@pytest.mark.parametrize(
    "code",
    [
        'var s = "ResourceLoader.load(x)" # load(y)',
        "var s = '''\nload(1)\n'''",
        'var s = r"""load("test")"""',
        'var s = "quote \\" load(x)"',
        'var x = self.load("res://a")',
        'var x = config.load("res://a")',
        'var x = preload("res://a")',
        'func f(ResourceLoader: ConfigFile):\n    var x = ResourceLoader.load(a)',
        'func f(load):\n    return load(a)',
        'for ResourceLoader in files:\n    var x = ResourceLoader.load(a)',
        'var ResourceLoader = cfg\nvar x = ResourceLoader.load(a)',
        'func load(path):\n    return load(path)',
        '@tool\nextends Node\nfunc f():\n    return load(x)',
        'var x = load(a).get_reference_count()',
        'var x = load(a)\nvar y = "unclosed',
        'var x = load(a',
        'var LanternProbe = 1\nvar x = load(y)',
        'var x = foo.\\\n    load(x)',
        'var x = foo.ResourceLoader.load(x)',
    ],
)
def test_skip_other_receivers_shadows_and_literals(code):
    assert wrap(code) == code


def test_original_expression_preserved_once():
    call = 'ResourceLoader.load(\r\n    next_path(")"), # )\r\n    "Texture2D"\r\n)'
    result = wrap("var t := " + call + " as Texture2D")
    assert result == "var t := LanternProbe.observe(" + call + ") as Texture2D"
    assert wrap(result) == result
    assert wrap('print("ok")\n    load(x)') == 'print("ok")\n    LanternProbe.observe(load(x))'
    assert wrap("return load(f(load(x)))") == (
        "return LanternProbe.observe(load(f(LanternProbe.observe(load(x)))))"
    )


def test_copy_integrity_and_probe_collision(tmp_path):
    p = tmp_path / "main.gd"
    data = b'\xef\xbb\xbfextends Node\r\nfunc f():\r\n    return load(p)\r\n'
    p.write_bytes(data)
    inputs = [(p.name, hashlib.sha256(data).hexdigest())]
    with pytest.raises(InterruptedError):
        instrument_copy(tmp_path, "lantern_probe.gd", inputs, lambda: True)
    with pytest.raises(ValueError, match="Rescan"):
        instrument_copy(tmp_path, "lantern_probe.gd", [(p.name, "bad")], lambda: False)
    assert p.read_bytes() == data
    hashes = instrument_copy(tmp_path, "lantern_probe1.gd", inputs, lambda: False)
    assert p.read_bytes() == data.replace(b"load(p)", b"LanternProbe1.observe(load(p))")
    assert hashes == {p.name: hashlib.sha256(p.read_bytes()).hexdigest()}
    plan = launch.Plan(tmp_path, p, "godot", True, 1, tmp_path, (), (), inputs)
    plan.verify_project(tmp_path, lambda: False, observed=hashes)
    p.write_bytes(data)
    with pytest.raises(ValueError, match="Rescan"):
        plan.verify_project(tmp_path, lambda: False, observed=hashes)


def test_do_not_write_linked_input(tmp_path):
    p = tmp_path / "source.gd"
    data = b"var x = load(p)"
    p.write_bytes(data)
    os.link(p, tmp_path / "main.gd")
    with pytest.raises(ValueError):
        instrument_copy(
            tmp_path, "lantern_probe.gd", [("main.gd", hashlib.sha256(data).hexdigest())],
            lambda: False,
        )
    assert p.read_bytes() == data


@pytest.mark.parametrize("end", ["2\tend\n", "2\t#\t2\t0\n", "", "2\tend", "3\tend\n"])
def test_returns_require_request_and_commit(tmp_path, end):
    snap = {"files": {"a.res": {}, "never": {}, "bad": {}}, "aliases": {"a": "a.res"}}
    path = tmp_path / "capture.log"
    path.write_text(
        "Godot Engine v4.5.1\nLoading resource: res://a\nLoading resource: res://bad\n"
        "Failed loading resource: res://bad\n"
    )
    info = service.parse_log(path, snap)
    tsv = tmp_path / "cache.tsv"
    tsv.write_text(
        "1\tres://a\n1\t#\t1\t0\n2\t+\tres://a\n2\t+\tres://never\n" + end
    )
    enhanced.merge(info, snap, tsv, lambda: False)
    assert info["completed"] == (["a.res"] if end in ("2\tend\n", "2\t#\t2\t0\n") else [])
    assert info["cached"] == info["seen"] == ["a.res"]
    assert info["first_frame"] == {"a.res": 1}
    assert info["failed"] == ["bad"]
    assert info["sampling"]["frames"] == (2 if "#" in end else 1)


def test_new_observations_do_not_invent_cache_hits_or_survive_replacement(tmp_path, monkeypatch):
    monkeypatch.setenv("LANTERN_HOME", str(tmp_path / "data"))
    store = service.Store()
    snap = {"snapshot_id": 1, "files": {"x": {"hash": "v1"}}, "aliases": {}}
    log, tsv = tmp_path / "capture.log", tmp_path / "cache.tsv"
    log.write_text("Godot Engine v4.5.1\nLoading resource: res://x\n")
    tsv.write_text("1\t+\tres://x\n1\t#\t3\t0\n")
    run = store.trace(tmp_path, snap, "", "", log, lambda: False, enhanced=True, cache_log=tsv)
    assert run["completed"] == run["seen"] == ["x"]
    assert not run["cached"] and not run["first_frame"]
    assert not any("Attempts only" in v or "No matching completion" in v for v in run["warnings"])
    new = {"snapshot_id": 2, "files": {"x": {"hash": "v2"}}}
    updated = service.current_run(new, run)
    assert not updated["completed"] and not updated["seen"] and not updated["valid"]
