"""Use real widgets, workers, database and reports without displaying a window."""

import json
import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog

from lantern.ui import Window


def wait(window):
    deadline = time.monotonic() + 20
    while window.job and time.monotonic() < deadline:
        QTest.qWait(10)
    assert not window.job
    assert not window.failures


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    monkeypatch.setenv("LANTERN_HOME", str(tmp_path / "history"))
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    window = Window()
    window.failures = []
    monkeypatch.setattr(window, "error", window.failures.append)
    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.resize(890, 448)
    window.show()
    root = tmp_path / "灯塔"
    root.mkdir()
    (root / "project.godot").write_text(
        '[application]\nconfig/name="Demo"\nrun/main_scene="res://main.tscn"\n',
        encoding="utf8",
    )
    (root / "main.tscn").write_text(
        '[gd_scene format=3]\n[ext_resource path="res://missing.tres"]\n',
        encoding="utf8",
    )
    for path in ("example.svg", "copy.svg"):
        (root / path).write_text("<svg/>", encoding="utf8")
    window.open_project(str(root / "project.godot"))
    wait(window)
    try:
        yield window, root
    finally:
        if window.job:
            window.job.requestInterruption()
            wait(window)
        window.close()
        app.processEvents()


def test_browse_and_compare(desktop):
    w, root = desktop
    assert w.stack.currentIndex() == 0
    for i, button in enumerate(w.nav):
        QTest.mouseClick(button, Qt.LeftButton)
        assert w.stack.currentIndex() == i
    w.go(1)
    w.files.search.setText("COPY")
    assert w.files.model.rowCount() == 1
    w.files.search.clear()
    w.files.filter.setCurrentIndex(w.files.filter.findData("duplicate"))
    assert w.files.model.rowCount() == w.dups.model.rowCount() == 2
    w.files.filter.setCurrentIndex(w.files.filter.findData("missing"))
    assert w.files.model.items[0][0] == "missing.tres"
    w.go(2)
    w.target.setCurrentText("main.tscn")
    w.graph()
    assert w.tree.topLevelItem(0).child(0).text(0) == "missing.tres"
    (root / "new.svg").write_text("<svg/>", encoding="utf8")
    w.scanbtn.click()
    wait(w)
    w.go(5)
    w.compare.click()
    wait(w)
    assert any(row[0] == "new.svg" and "added" in row[-2] for row in w.changes.rows)


def test_selection_survives_language_and_rescan(desktop, monkeypatch, tmp_path):
    w, _ = desktop
    log = tmp_path / "runtime.log"
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(log), ""))
    monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kwargs: ("demo", True))
    for p in ("example.svg", "copy.svg"):
        log.write_text(
            f"Godot Engine v4.7\nCompleted load for: 'res://{p}'\n", encoding="utf8"
        )
        w.importbtn.click()
        wait(w)
    assert w.data["stats"]["observed"] == 2
    w.sessions.setCurrentItem(w.sessions.topLevelItem(1))
    w.toggle_runs(False)
    assert w.data["stats"]["observed"] == 1
    w.language()
    assert w.data["files"]["example.svg"]["latest"]
    w.scanbtn.click()
    wait(w)
    assert w.data["stats"]["observed"] == 1
    report = tmp_path / "dashboard.json"
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda *_: (str(report), "JSON (*.json)")
    )
    w.outbtn.click()
    wait(w)
    assert json.loads(report.read_text(encoding="utf8"))["stats"]["observed"] == 1
    w.toggle_runs(True)
    assert w.data["stats"]["observed"] == 2
