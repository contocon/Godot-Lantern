import csv
import json

from lantern.service import Store, analyze, export


def test_mixed_trace_reports(tmp_path, monkeypatch):
    monkeypatch.setenv("LANTERN_HOME", str(tmp_path / "db"))
    root = tmp_path / "demo"
    root.mkdir()
    (root / "project.godot").write_text('[application]\nconfig/name="test"\n')
    (root / "灯.svg").write_text("<svg/>")
    snapshot = Store().scan(root, [], lambda *_: None, lambda: False)
    snapshot["missing"] = {"lost.svg": ["main.gd"]}
    legacy = {
        "id": 1,
        "name": "old",
        "start": "t0",
        "end": "t1",
        "warnings": [],
        "seen": ["灯.svg"],
        "valid": True,
    }
    sample = {
        "frames": 240,
        "rounds": 2,
        "median_us": 306.7,
        "p95_us": 585.1,
        "matched": 1,
        "requests": 2,
    }
    current = dict(
        legacy,
        id=2,
        name="<test>",
        attempts=["灯.svg", "project.godot"],
        cached=["灯.svg"],
        first_frame={"灯.svg": 17},
        sampling=sample,
    )
    preload = dict(
        current,
        id=3,
        attempts=[],
        first_frame={"灯.svg": 9},
        sampling=dict(sample, matched=0, requests=0),
    )
    d = analyze(snapshot, [preload, current, legacy])
    d["files"]["灯.svg"]["cached"] = [3, 2]
    d["files"]["project.godot"].pop("cached", None)
    for ext in ["json", "csv", "html"]:
        export(d, tmp_path / f"out.{ext}")
    detail = json.loads((tmp_path / "out.json").read_text(encoding="utf8"))
    assert detail["runs"][1]["sampling"] == sample
    assert detail["runs"][1]["first_frame"] == {"灯.svg": 17}
    assert "sampling" not in detail["runs"][2]
    with (tmp_path / "out.csv").open(encoding="utf-8-sig", newline="") as src:
        rows = {row["path"]: row for row in csv.DictReader(src)}
    assert all(None not in r and None not in r.values() for r in rows.values())
    entry = rows["灯.svg"]
    assert entry["cached"] == "3 | 2"
    assert entry["first_frame"] == "#3 → 9 | #2 → 17"
    assert entry["matched/requests"] == "#3 → 0/0 | #2 → 1/2 (50.00%)"
    assert rows["project.godot"]["p95_us"] == "#2 → 585.1"
    assert rows["lost.svg"]["first_frame"] == ""
    html = (tmp_path / "out.html").read_text(encoding="utf8")
    for text in ["&lt;test&gt;", "0.4.2 Beta", "1/2 (50.00%)", "0/0", "306.7", "#2 → 17"]:
        assert text in html
    assert "0/0 (" not in html and "<test>" not in html
