import csv
import json

from lantern.service import Store, analyze, export


def test_review_summary(tmp_path, monkeypatch):
    monkeypatch.setenv("LANTERN_HOME", str(tmp_path / "history"))
    root = tmp_path / "demo"
    root.mkdir()
    (root / "project.godot").write_text('[application]\nconfig/name="Demo"\n')
    for path in ["small.svg", "big&bold.svg", "cached.svg"]:
        (root / path).write_text("<svg/>")
    raw = Store().scan(root, [], lambda *_: None, lambda: False)
    old = {
        "id": 1,
        "name": "old",
        "valid": True,
        "seen": [],
        "start": "1",
        "end": "2",
        "warnings": [],
    }
    run = dict(
        old,
        id=2,
        name="<test>",
        seen=["cached.svg"],
        automatic=True,
        added=1,
        method="godot",
    )
    d = analyze(raw, [run, old])
    d["files"]["small.svg"]["review_reason"] = "unobserved"
    d["files"]["big&bold.svg"].update(review_reason="unreachable", size=300)
    for ext in ["csv", "json", "html"]:
        export(d, tmp_path / f"out.{ext}")
    html = (tmp_path / "out.html").read_text(encoding="utf8")
    assert "0.5.0 Beta" in html and "工程副本" in html and "Selected runs 2" in html
    assert "&lt;test&gt;" in html and "<test>" not in html
    assert "New vs. prior history" in html
    summary = html.split("Review by size")[1].split("</table>")[0]
    assert summary.index("big&amp;bold.svg") < summary.index("small.svg")
    assert "入口不可达" in summary and "动态加载" in summary
    assert "cached.svg" not in summary
    with (tmp_path / "out.csv").open(encoding="utf-8-sig", newline="") as src:
        rows = {r["path"]: r for r in csv.DictReader(src)}
    assert rows["big&bold.svg"]["review_reason"] == "unreachable"
    assert rows["small.svg"]["review_reason"] == "unobserved"
    assert rows["cached.svg"]["review_reason"] == ""
    data = json.loads((tmp_path / "out.json").read_text(encoding="utf8"))
    assert data["files"]["big&bold.svg"]["review_reason"] == "unreachable"
    assert data["runs"][0]["added"] == 1


def test_no_runs_vs_zero(tmp_path, monkeypatch):
    monkeypatch.setenv("LANTERN_HOME", str(tmp_path / "history"))
    root = tmp_path / "demo"
    root.mkdir()
    (root / "project.godot").write_text("[application]\n", encoding="utf8")
    (root / "level.tscn").write_text("[gd_scene format=3]\n", encoding="utf8")
    db = Store()
    raw = db.scan(root, [], lambda *_: None, lambda: False)
    for key, label in [("static", "暂无运行记录"), ("unchecked", "未勾选记录")]:
        data = analyze(raw, [])
        if key == "unchecked":
            data["runs_unselected"] = True
        dest = tmp_path / f"{key}.html"
        export(data, dest)
        html = dest.read_text(encoding="utf8")
        assert label in html and "Selected runs 0" in html
        assert "0.0%" not in html
    log = tmp_path / "attempt.log"
    log.write_text("Godot Engine v4.7\nLoading resource: res://level.tscn\n")
    run = db.trace(root, raw, "attempt", "", log, lambda: False)
    export(analyze(raw, [run]), tmp_path / "attempt.html")
    html = (tmp_path / "attempt.html").read_text(encoding="utf8")
    assert "Loaded 0 (0.0%)" in html and "Attempts only 1" in html
    assert "Selected runs 1" in html and "No runs" not in html


def test_report_distinguishes_inference_history_and_current(tmp_path, monkeypatch):
    monkeypatch.setenv("LANTERN_HOME", str(tmp_path / "history"))
    root = tmp_path / "game"
    root.mkdir()
    (root / "project.godot").write_text("[application]\n")
    (root / "a.svg").write_text("<svg/>")
    script = root / "main.gd"
    script.write_text("extends Node\n")
    db = Store()
    first = db.scan(root, [], lambda *_: None, lambda: False)
    log = tmp_path / "one.log"
    log.write_text("Completed load for: 'res://a.svg'\n")
    db.trace(root, first, "private", "", log, lambda: False)
    script.write_text('const N = ["a"]\nfunc fetch(i): return load("res://" + N[i] + ".svg")\n')
    second = db.scan(root, [], lambda *_: None, lambda: False)
    data = analyze(second, db.runs(root))
    for ext in ["html", "csv", "json"]:
        export(data, tmp_path / ("report." + ext), anonymous=True)
    html = (tmp_path / "report.html").read_text(encoding="utf8")
    assert "仅有历史记录，请复测" in html and "main.gd:2" in html and "历史 #1" in html
    with (tmp_path / "report.csv").open(encoding="utf-8-sig", newline="") as stream:
        item = next(r for r in csv.DictReader(stream) if r["path"] == "a.svg")
    assert item["potential_sources"] == "main.gd:2"
    assert item["historical_runs"] == "1" and item["runs"] == ""
    text = (tmp_path / "report.json").read_text(encoding="utf8")
    item = json.loads(text)["files"]["a.svg"]
    assert item["potential"] == [["main.gd", 2]] and item["history"] == [1]
    assert "loaded" not in item["tags"] and not item["runs"]
    assert all(word not in text for word in ("private", "fingerprints", "_cache", '"revision"'))
    db.trace(root, second, "again", "", log, lambda: False)
    updated = analyze(second, db.runs(root))
    item = updated["files"]["a.svg"]
    assert item["history"] == [1] and item["runs"] == [2]
    assert updated["stats"]["observed"] == updated["runs"][0]["added"] == 1
