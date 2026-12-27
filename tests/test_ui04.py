"""Desktop flow checks. Use a fake launcher and real project scan/import."""

import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QLineEdit

from lantern import service
from lantern.ui import Window


def settle(w):
    stop = time.monotonic() + 20
    while w.job and time.monotonic() < stop:
        QTest.qWait(10)
    assert not w.job and not w.failures


@pytest.fixture
def screen(tmp_path, monkeypatch):
    monkeypatch.setenv("LANTERN_HOME", str(tmp_path / "store"))
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    root = tmp_path / "demo"
    root.mkdir()
    (root / "project.godot").write_text('[application]\nconfig/name="Demo"\n')
    (root / "review.svg").write_text("<svg/>")
    (root / "observed.svg").write_text("<svg id='example'/>")
    w = Window()
    w.failures = []
    monkeypatch.setattr(w, "error", w.failures.append)
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.resize(890, 448)
    w.show()
    w.open_project(root)
    settle(w)
    try:
        yield w
    finally:
        if w.job:
            w.job.requestInterruption()
            settle(w)
        w.close()
        app.processEvents()


def test_private_export_setting(screen):
    assert screen.anonymous.isChecked()
    screen.anonymous.setChecked(False)
    screen.language()
    assert not screen.anonymous.isChecked()
    screen.anonymous.setChecked(True)
    assert screen.db.setting("anonymous") == "1"


def test_play_and_review(screen, tmp_path, monkeypatch):
    w = screen
    log = tmp_path / "run.log"
    log.write_text("Godot Engine v4.7\nCompleted load for: 'res://observed.svg'\n")
    engine = tmp_path / "godot.exe"
    engine.touch()
    monkeypatch.setattr(service, "auto_kind", lambda root: "godot")
    monkeypatch.setattr(service, "find_engine", lambda: str(engine))
    prompts = []

    def accept(dialog):
        prompts.append(" ".join(x.text() for x in dialog.findChildren(QLabel)))
        dialog.findChild(QLineEdit).setText("Night market")
        return QDialog.Accepted

    monkeypatch.setattr(QDialog, "exec", accept)
    original = w.db.trace
    calls = []

    def launch(root, raw, name, exe, source, cancel, *, automatic, progress, approval):
        assert str(approval.engine) == exe and approval.method == "godot"
        calls.append((automatic, exe, name, source))
        progress(1, 1)
        return dict(original(root, raw, name, "", log, cancel), added=1)

    monkeypatch.setattr(w.db, "trace", launch)
    w.playbtn.click()
    settle(w)
    assert len(prompts) == 1 and "临时副本" in prompts[0] and "磁盘" in prompts[0]
    assert calls == [(True, str(engine), "Night market", "")]
    assert w.stack.currentIndex() == 3 and "新增确认 1" in w.status.text()
    w.files.search.setText("observed")
    w.reviewbtn.click()
    assert w.stack.currentIndex() == 1
    assert w.files.filter.currentData() == "review"
    assert [row[0] for row in w.files.model.items] == ["review.svg"]
    assert "入口" in w.review_reason({"review_reason": "unreachable"})
    w.language()
    assert w.playbtn.text() == "Play && analyze"  # Qt renders && as a literal &.
    assert "dynamic paths" in w.review_reason({"review_reason": "unobserved"})


def test_play_cancel_and_unknown(screen, monkeypatch, synthetic_sts):
    w = screen
    w.open_project(synthetic_sts)
    settle(w)
    assert service.auto_kind(w.root) == "sts2"
    prompts = []

    def cancel(dialog):
        prompts.append(" ".join(x.text() for x in dialog.findChildren(QLabel)))
        return QDialog.Rejected

    monkeypatch.setattr(QDialog, "exec", cancel)
    w.playbtn.click()
    assert "LanternProbe" in prompts[0]
    assert not w.job and not w.db.runs(w.root)
    monkeypatch.setattr(service, "auto_kind", lambda root: "")
    monkeypatch.setattr(w, "details", lambda title, text: prompts.append(text))
    w.playbtn.click()
    assert "导入已有日志" in prompts[-1]
    assert not w.job and not w.db.runs(w.root)
