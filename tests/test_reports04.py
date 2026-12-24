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
    assert "0.4.1" in html and "工程副本" in html and "Selected runs 2" in html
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
