"""Exercise the enhanced runtime controls with a tiny local capture."""

import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox

from lantern.ui import Window


def settle(w):
    deadline = time.monotonic() + 20
    while w.job and time.monotonic() < deadline:
        QTest.qWait(10)
    assert not w.job
    assert not w.errors


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("LANTERN_HOME", str(tmp_path / "db"))
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    root = tmp_path / "demo"
    root.mkdir()
    (root / "project.godot").write_text('[application]\nconfig/name="Demo"\n')
    (root / "example.svg").write_text("<svg/>")
    w = Window()
    w.errors = []
    monkeypatch.setattr(w, "error", w.errors.append)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("demo", True))
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.show()
    try:
        w.open_project(root)
        settle(w)
        w.go(3)
        assert not w.enhanced.isChecked()
        w.enhanced.click()
        yield w
    finally:
        if w.job:
            w.job.requestInterruption()
            settle(w)
        w.close()
        app.processEvents()


def test_import_pair(runtime, tmp_path, monkeypatch):
    w = runtime
    log = tmp_path / "demo.log"
    tsv = tmp_path / "demo.tsv"
    log.write_text("Godot Engine v4.7\nLoading resource: res://example.svg\n")
    tsv.write_text("1\tres://example.svg\n1\t#\t450.3\t0\n")
    choices = iter((str(log), "", str(log), str(tsv)))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (next(choices), ""))
    w.importbtn.click()
    assert not w.job and not w.db.runs(w.root)
    w.importbtn.click()
    settle(w)
    assert "缓存命中 1" in w.runinfo.toPlainText()
    assert "1/1" in w.runinfo.toPlainText()
    assert "0.450" in w.runinfo.toPlainText()
    assert "缓存命中 1" in w.merged.text()
    w.files.filter.setCurrentIndex(w.files.filter.findData("cached"))
    assert w.files.model.rowCount() == 1
    details = []
    monkeypatch.setattr(w, "details", lambda title, body: details.append(body))
    w.inspect("example.svg")
    assert "首次命中帧 1" in details[-1]
    w.language()
    assert w.enhanced.isChecked()
    f = w.observed.filter
    f.setCurrentIndex(f.findData("cached"))
    assert f.currentText() == "Cache hit"
    assert w.observed.model.rowCount() == 1
    assert "Cache hit" in w.observed.model.items[0][2]
    w.inspect("example.svg")
    assert "First hit frame 1" in details[-1]
    w.probe_help()
    assert "docs/enhanced.md" in details[-1]


def test_launch_options(runtime, tmp_path, monkeypatch):
    w = runtime
    engine = tmp_path / "engine.exe"
    engine.touch()
    w.db.set_setting("engine", str(engine))
    calls = []
    prompts = []

    def confirm(box):
        prompts.append(box.text())

    def accepted(box):
        return next(
            b for b in box.buttons() if box.buttonRole(b) == QMessageBox.AcceptRole
        )

    monkeypatch.setattr(QMessageBox, "exec", confirm)
    monkeypatch.setattr(QMessageBox, "clickedButton", accepted)
    monkeypatch.setattr(w, "start", lambda work, *a, **kw: work(None, lambda: False))

    def observed(*a, approval, **kw):
        assert approval.engine == engine and approval.enhanced == bool(kw)
        calls.append(kw)

    monkeypatch.setattr(w.db, "trace", observed)
    w.testbtn.click()
    assert calls == [{"enhanced": True}]
    assert "副本" in prompts[0] and "个人目录" in prompts[0]
    w.enhanced.click()
    w.testbtn.click()
    assert calls[-1] == {}
