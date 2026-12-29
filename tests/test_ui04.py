"""Desktop flow checks. Use a fake launcher and real project scan/import."""

import os
import time
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
)

from lantern import main, service
from lantern.ui import Window


@pytest.fixture
def terms(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "独立 用户"))
    path = tmp_path / "WINDOWS-TERMS.txt"
    source = Path(__file__).resolve().parents[1] / "packaging/windows" / path.name
    path.write_bytes(source.read_bytes())
    yield path
    app.processEvents()


def test_windows_terms_require_explicit_consent_and_recheck_text(terms, monkeypatch):
    receipt = main._terms_receipt()
    choices = iter(["decline", "unconfirmed", "accept"])

    def decide(dialog):
        body = dialog.findChild(QPlainTextEdit)
        assert body.isReadOnly()
        assert body.toPlainText() == terms.read_text("utf-8-sig")
        choice = dialog.findChild(QCheckBox)
        buttons = dialog.findChildren(QPushButton)
        agree = next(b for b in buttons if "Agree" in b.text())
        assert not choice.isChecked() and not agree.isEnabled()
        assert any(b.isDefault() and "Decline" in b.text() for b in buttons)
        action = next(choices)
        if action == "decline":
            return QDialog.Rejected
        if action == "accept":
            choice.click()
            assert agree.isEnabled()
        return QDialog.Accepted

    monkeypatch.setattr(QDialog, "exec", decide)
    assert not main.windows_terms(terms.parent, interactive=False)
    assert not main.windows_terms(terms.parent, interactive=True)
    assert not main.windows_terms(terms.parent, interactive=True)
    assert not receipt.parent.exists()
    assert main.windows_terms(terms.parent, interactive=True)
    assert main.windows_terms(terms.parent, interactive=False)
    assert main.windows_terms(terms.parent, interactive=True)
    assert receipt.read_text("ascii") == main._TERMS_SHA256
    original = terms.read_text("utf-8-sig")
    terms.write_bytes(original.replace("\n", "\r\n").encode("utf-8"))
    assert main.windows_terms(terms.parent, interactive=False)
    messages = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *a: messages.append(a[-1]))
    terms.write_text(original[:-80], encoding="utf8")
    assert not main.windows_terms(terms.parent, interactive=True)
    assert "WINDOWS-TERMS.txt" in messages[0] and "reinstall" in messages[0]
    terms.unlink()
    assert not main.windows_terms(terms.parent, interactive=False)


def test_windows_terms_reject_linked_receipt_and_preserve_files(terms, monkeypatch):
    receipt = main._terms_receipt()
    receipt.parent.mkdir(parents=True)
    receipt.write_bytes(b"unrelated file")
    monkeypatch.setattr(main, "_ask_terms", lambda text: True)
    assert main.windows_terms(terms.parent, interactive=True)
    assert not main.windows_terms(terms.parent, interactive=False)
    assert receipt.read_bytes() == b"unrelated file"
    receipt.unlink()
    other = terms.parent / "fixture"
    other.write_bytes(main._TERMS_SHA256.encode("ascii"))
    try:
        receipt.hardlink_to(other)
    except OSError:
        pytest.skip("Hard links unavailable")
    assert not main.windows_terms(terms.parent, interactive=False)
    assert main.windows_terms(terms.parent, interactive=True)
    assert other.read_text("ascii") == main._TERMS_SHA256


def test_windows_terms_missing_user_storage(terms, monkeypatch):
    monkeypatch.delenv("LOCALAPPDATA")
    monkeypatch.setattr(main, "_ask_terms", lambda text: True)
    assert main.windows_terms(terms.parent, interactive=True)
    assert not main.windows_terms(terms.parent, interactive=False)


def test_unavailable_data_can_exit_without_creating_a_new_store(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    home = tmp_path / "旧 数据"
    home.mkdir()
    original = home / "lantern.db"
    original.write_bytes(b"broken fixture" * 400)
    monkeypatch.setenv("LANTERN_HOME", str(home))

    def cancel(dialog):
        labels = "\n".join(item.text() for item in dialog.findChildren(QLabel))
        assert str(home) in labels and "LANTERN_HOME" in labels
        assert "备份" in labels and "Back up" in labels
        default = next(b for b in dialog.findChildren(QPushButton) if b.isDefault())
        assert "Exit" in default.text()
        return QDialog.Rejected

    monkeypatch.setattr(QDialog, "exec", cancel)
    assert main.startup_window() is None
    assert list(tmp_path.iterdir()) == [home]
    assert original.read_bytes() == b"broken fixture" * 400
    app.processEvents()


def test_new_recovery_directory_is_tied_to_one_source(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    monkeypatch.delenv("LANTERN_HOME", raising=False)
    target = tmp_path / "data-recovery"
    window = main._separate_window(tmp_path / "data", str(target))
    assert window.db.home == target
    window.close()
    with pytest.raises(main.UnsafePath):
        main._separate_window(tmp_path / "other", str(target))
    assert "LANTERN_HOME" not in os.environ
    app.processEvents()


def test_bad_database_retry_and_reopen_separate_store(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    home = tmp_path / "坏库"
    home.mkdir()
    original = home / "lantern.db"
    original.write_bytes(b"invalid sqlite database" * 200)
    unrelated = tmp_path / "other"
    monkeypatch.setenv("LANTERN_HOME", str(unrelated))
    service.Store().set_setting("test", "untouched")
    before = (unrelated / "lantern.db").read_bytes()
    monkeypatch.setenv("LANTERN_HOME", str(home))
    recovery = tmp_path / "恢复 目录"
    recovery.mkdir()
    choices = iter(["relative", home, home / "inside", unrelated, recovery, recovery])

    def choose(dialog):
        folder = dialog.findChild(QLineEdit)
        path = next(choices)
        if path == "relative":
            assert folder.text() == str(tmp_path / "坏库-recovery")
        folder.setText(str(path))
        return QDialog.Accepted

    monkeypatch.setattr(QDialog, "exec", choose)
    window = main.startup_window()
    assert window.db.home == recovery
    window.db.set_setting("language", "en")
    window.close()
    reopened = main.startup_window()
    assert reopened.db.home == recovery and reopened.en
    reopened.close()
    app.processEvents()
    assert os.environ["LANTERN_HOME"] == str(home)
    assert not (home / "inside").exists()
    assert original.read_bytes() == b"invalid sqlite database" * 200
    assert (unrelated / "lantern.db").read_bytes() == before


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


def test_pack_runtime_button_never_stages_a_copy(screen, monkeypatch, synthetic_pack):
    w = screen
    w.open_project(synthetic_pack)
    settle(w)
    assert w.packed and not service.auto_kind(w.root)
    assert w.playbtn.text() == "运行追踪"
    monkeypatch.setattr(w, "play_prompt", lambda *_: pytest.fail("automatic launch"))
    w.playbtn.click()
    assert w.stack.currentIndex() == 3
    assert "导入已有日志" in w.runtime_hint.text()
    assert "PCK" in w.runinfo.toPlainText() and "试玩并分析" not in w.runinfo.toPlainText()
    with w.db.db() as db:
        history = {
            "automatic": True, "method": "legacy", "name": "previous",
            "seen": [], "valid": False, "warnings": [], "start": "a", "end": "b",
        }
        db.execute(
            "INSERT INTO sessions(root,body) VALUES (?,?)",
            (w.root, service.pack(history)),
        )
    w.update_pages()
    assert "previous" in w.runinfo.toPlainText() and "试玩并分析" not in w.runinfo.toPlainText()
    w.enhanced.setChecked(True)
    assert "导出前" in w.runtime_hint.text()
    w.language()
    assert w.playbtn.text() == "Runtime"
    assert not w.job and len(w.db.runs(w.root)) == 1
    w.open_project(Path(__file__).resolve().parents[1] / "examples/beacon")
    settle(w)
    assert w.playbtn.text() == "Play && analyze"
    assert "Play & analyze" in w.runtime_hint.text()


def test_version_and_candidate_details(screen, tmp_path, monkeypatch):
    w = screen
    details = []
    monkeypatch.setattr(w, "details", lambda title, text: details.append(text))
    script = Path(w.root) / "game.gd"
    script.write_text('const N = ["observed", "review"]\nfunc test(i):\n'
                      '    load("res://" + N[i] + ".svg")\n')
    w.scanbtn.click()
    settle(w)
    w.inspect("review.svg")
    assert "潜在动态引用" in details[-1] and "game.gd:3" in details[-1]
    assert "已确认加载" not in details[-1]
    log = tmp_path / "one.log"
    log.write_text("Completed load for: 'res://observed.svg'\n")
    w.db.trace(w.root, w.raw, "first", "", log, lambda: False)
    w.scanbtn.click()
    settle(w)
    assert w.data["stats"]["observed"] == 1
    script.write_text("func test(i): pass\n")
    w.scanbtn.click()
    settle(w)
    assert "复测" in w.runinfo.toPlainText() and w.metrics[1][0].text() == "—"
    assert w.sessions.topLevelItem(0).text(1) == "—"
    w.inspect("observed.svg")
    assert "历史曾加载" in details[-1] and "复测" in details[-1]
    assert "已确认加载" not in details[-1]
    w.language()
    w.inspect("observed.svg")
    assert "Historical load" in details[-1] and "Retest" in details[-1]
    assert not w.failures
