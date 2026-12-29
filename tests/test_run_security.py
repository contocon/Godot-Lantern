"""Local, inert fixtures for launch consent and temporary-directory ownership."""

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, Qt, QTimer, QUrl
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
)

from lantern import launch, main, play, service, ui


@pytest.fixture
def rehearsal(tmp_path, monkeypatch):
    monkeypatch.setenv("LANTERN_HOME", str(tmp_path / "提灯 数据"))
    root = tmp_path / "可信 测试"
    root.mkdir()
    (root / "project.godot").write_text('[application]\nconfig/name="<b>Demo</b>"\n')
    (root / "a.svg").write_text("<svg/>")
    exe = tmp_path / "Godot.exe"
    exe.write_bytes(b"inert")
    calls = []

    def forbidden(*args, **kwargs):
        calls.append("started")
        raise AssertionError("Unexpected launch")

    monkeypatch.setattr(subprocess, "Popen", forbidden)
    yield root, exe
    assert not calls


@pytest.fixture
def viewer(rehearsal, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    w = ui.Window()
    w.failures = []
    monkeypatch.setattr(w, "error", w.failures.append)
    monkeypatch.setattr(
        QInputDialog, "getText", lambda *a, **kw: ("<b>sample</b>", True)
    )
    w.db.set_setting("engine", str(rehearsal[1]))
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.resize(890, 448)
    w.show()
    try:
        yield w
    finally:
        if w.job:
            w.job.requestInterruption()
            settle(w)
        w.close()
        app.processEvents()


def settle(w):
    deadline = time.monotonic() + 20
    while w.job and time.monotonic() < deadline:
        QApplication.processEvents()
        time.sleep(0.01)  # Let the Python scan thread run between Qt events.
    assert not w.job


def test_static_cli_drop_history_and_import(
    viewer, rehearsal, synthetic_pack, tmp_path, monkeypatch
):
    root, exe = rehearsal
    w = viewer
    log = tmp_path / "source.log"
    tsv = tmp_path / "source.tsv"
    log.write_text("Completed load for: 'res://a.svg'\n")
    tsv.write_text("1\tres://a.svg\n1\t#\t2\t0\n")
    originals = {
        p: p.read_bytes() for p in [log, tsv, exe, *root.iterdir(), synthetic_pack]
    }
    app = QApplication.instance()
    with monkeypatch.context() as patch:
        patch.setattr(sys, "argv", ["Lantern", str(root / "project.godot")])
        patch.setattr(main, "QApplication", lambda argv: app)
        patch.setattr(app, "exec", lambda: 0)
        patch.setattr(main, "Window", lambda: w)
        assert main.main() == 0
    settle(w)
    assert w.raw["name"] == "<b>Demo</b>"

    class Drop:
        data = QMimeData()
        accepted = False

        def mimeData(self):
            return self.data

        def acceptProposedAction(self):
            self.accepted = True

    drop = Drop()
    drop.data.setUrls([QUrl.fromLocalFile(str(synthetic_pack))])
    w.dropEvent(drop)
    settle(w)
    assert drop.accepted and w.packed
    w.projects.activated.emit(w.projects.findData(str(root)))
    settle(w)
    assert w.root == str(root)
    choices = iter([str(log), str(log), str(tsv)])
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (next(choices), ""))
    for enhanced in [False, True]:
        w.enhanced.setChecked(enhanced)
        w.importbtn.click()
        settle(w)
    assert not w.failures and len(w.db.runs(root)) == 2
    assert "<b>sample</b>" in w.runinfo.toPlainText()
    assert w.sessions.topLevelItem(0).toolTip(0) == ""
    assert all(
        item.textFormat() == Qt.PlainText
        for item in w.findChildren(QLabel)
        if "<b>" in item.text()
    )
    assert all(path.read_bytes() == data for path, data in originals.items())
    assert not (w.db.home / "profiles").exists()


def test_cancel_close_and_keyboard(viewer, rehearsal, synthetic_pack, monkeypatch):
    w = viewer
    monkeypatch.setattr(
        QFileDialog,
        "getOpenFileName",
        lambda *_: (str(synthetic_pack.with_suffix(".exe")), ""),
    )
    observed = []

    def reject():
        dialog = QApplication.activeModalWidget()
        focus = dialog.focusWidget()
        text = (
            dialog.text()
            if isinstance(dialog, QMessageBox)
            else dialog.findChild(QPlainTextEdit).toPlainText()
        )
        observed.append((focus.text() if isinstance(focus, QPushButton) else "", text))
        if len(observed) % 2:
            QTest.keyClick(dialog, Qt.Key_Return)
        else:
            dialog.close()

    for source in (rehearsal[0], synthetic_pack):
        w.open_project(source)
        settle(w)
        w.enhanced.setChecked(False)
        for btn, enhanced in (
            (w.playbtn, False),
            (w.testbtn, False),
            (w.testbtn, True),
        ):
            if source == synthetic_pack and btn is w.playbtn:
                btn.click()
                assert w.stack.currentIndex() == 3
                assert "EXE" in w.runtime_hint.text() and not w.job
                continue
            w.enhanced.setChecked(enhanced)
            QTimer.singleShot(0, reject)
            btn.click()
            settle(w)
            assert not w.failures and not w.db.runs(source)
        w.language()
    assert [s for s, _ in observed] == ["取消"] * 3 + ["Cancel"] * 2
    assert all(str(synthetic_pack.with_suffix(".exe")) in text for _, text in observed[3:])
    assert "Godot.exe" in observed[0][1] and "play" in observed[0][1]
    assert not (w.db.home / "profiles").exists()


def test_replaced_after_ui_acceptance(viewer, rehearsal, monkeypatch):
    root, exe = rehearsal
    console = exe.with_name("Godot_console.exe")
    console.touch()
    w = viewer
    w.db.set_setting("engine", str(console))
    w.open_project(root)
    settle(w)

    def accept(dialog):
        assert str(exe) in dialog.findChild(QPlainTextEdit).toPlainText()
        exe.write_bytes(b"other")
        return QDialog.Accepted

    monkeypatch.setattr(QDialog, "exec", accept)
    w.playbtn.click()
    settle(w)
    assert w.failures and not w.db.runs(root)
    assert not (w.db.home / "profiles").exists()


@pytest.mark.parametrize(
    "mode",
    ["project", "manual-probe", "godot", "pck", "pck-exe"],
)
def test_bound_to_target_and_mode(rehearsal, synthetic_pack, mode):
    root, exe = rehearsal
    if mode in ("pck", "pck-exe"):
        root, exe = synthetic_pack, synthetic_pack.with_suffix(".exe")
    db = service.Store()
    snap = db.scan(root, [], lambda *_: None, lambda: False)
    options = {
        "automatic": mode == "godot",
        "enhanced": mode == "manual-probe",
    }
    plan = launch.review(db.home, root, snap, exe, **options)
    target = {
        "pck": root,
        "godot": root / "project.godot",
    }.get(mode, exe)
    # Same length and timestamp, different bytes.
    before = target.stat()
    target.write_bytes(b"x" * before.st_size)
    os.utime(target, ns=(before.st_atime_ns, before.st_mtime_ns))
    with pytest.raises(ValueError, match="changed"):
        db.trace(root, snap, "test", exe, "", lambda: False, approval=plan, **options)
    assert not plan.tmp.exists() and not db.runs(root)
    assert not (db.home / "profiles").exists()


def test_approval_is_single_use(rehearsal):
    root, exe = rehearsal
    db = service.Store()
    snap = db.scan(root, [], lambda *_: None, lambda: False)
    review = launch.review(db.home, root, snap, exe)
    with pytest.raises(ValueError):
        db.trace(root, snap, "", exe, "", lambda: False)
    with pytest.raises(ValueError):
        db.trace(root, snap, "", exe, "", lambda: False, enhanced=True, approval=review)
    with pytest.raises(ValueError, match="confirmation"):
        db.trace(root, snap, "", exe, "", lambda: False, approval=review)
    assert not db.runs(root) and not review.tmp.exists()


def test_workspace_replacement_is_preserved(rehearsal):
    root, exe = rehearsal
    db = service.Store()
    snap = db.scan(root, [], lambda *_: None, lambda: False)
    plan = launch.review(db.home, root, snap, exe)
    with launch.workspace(db.home, plan) as tmp:
        tmp.rename(tmp.with_name("moved"))
        tmp.mkdir()
        sentinel = tmp / "sentinel"
        sentinel.write_text("preserve")
    assert sentinel.read_text() == "preserve"


def test_copy_failure_keeps_source_and_starts_nothing(rehearsal, monkeypatch):
    root, exe = rehearsal
    before = {p: p.read_bytes() for p in root.iterdir()}
    db = service.Store()
    snap = db.scan(root, [], lambda *_: None, lambda: False)
    plan = launch.review(db.home, root, snap, exe, automatic=True)

    def fail_copy(*args, **kwargs):
        raise OSError("copy failure")

    monkeypatch.setattr(play, "_write_copy", fail_copy)
    with pytest.raises(OSError, match="copy failure"):
        db.trace(root, snap, "", exe, "", lambda: False, automatic=True, approval=plan)
    assert not plan.tmp.exists() and not db.runs(root)
    assert not (db.home / "profiles").exists()
    assert before == {p: p.read_bytes() for p in root.iterdir()}


@pytest.mark.parametrize("enhanced", [False, True])
def test_pack_refuses_automatic_reuse(rehearsal, synthetic_pack, enhanced):
    root = synthetic_pack
    exe = root.with_suffix(".exe")
    db = service.Store()
    snap = db.scan(root, [], lambda *_: None, lambda: False)
    plan = launch.review(db.home, root, snap, exe, enhanced=enhanced)
    with pytest.raises(ValueError, match="changed"):
        db.trace(root, snap, "", exe, "", lambda: False, approval=plan, automatic=True)
    assert not plan.tmp.exists() and not db.runs(root)
    assert not (db.home / "profiles").exists()


@pytest.mark.parametrize("automatic", [True, False])
@pytest.mark.parametrize("change", ["same-size", "missing", "unused", "config"])
def test_stale_asset_rejected_before_capture(rehearsal, automatic, change):
    root, exe = rehearsal
    unused = root / "idle.wav"
    unused.write_bytes(b"original")
    db = service.Store()
    snap = db.scan(root, [], lambda *_: None, lambda: False)
    if change == "missing":
        unused.unlink()
    elif change == "unused":
        unused.write_bytes(b"new sound")
    elif change == "config":
        (root / "project.godot").write_text("[application]\n")
    else:
        icon = root / "a.svg"
        before = icon.stat()
        icon.write_bytes(b"<new/>")
        os.utime(icon, ns=(before.st_atime_ns, before.st_mtime_ns))
    plan = launch.review(db.home, root, snap, exe, automatic=automatic)
    with pytest.raises(ValueError, match="Rescan"):
        db.trace(
            root, snap, "", exe, "", lambda: False, approval=plan, automatic=automatic
        )
    assert not db.runs(root) and not plan.tmp.exists()
    assert not (db.home / "traces").exists()
    assert db.get(snap["snapshot_id"]) == snap
    if change == "same-size":
        import hashlib

        with pytest.raises(InterruptedError):
            db.scan(root, [], lambda *_: None, lambda: True)
        fresh = db.scan(root, [], lambda *_: None, lambda: False)
        assert fresh["reused"] == 0
        assert fresh["files"]["a.svg"]["hash"] == hashlib.sha256(b"<new/>").hexdigest()
        assert db.scan(root, [], lambda *_: None, lambda: False)["reused"] > 0


def test_import_changing_a_staged_asset_prevents_play(rehearsal, monkeypatch):
    root, exe = rehearsal
    db = service.Store()
    snap = db.scan(root, [], lambda *_: None, lambda: False)
    plan = launch.review(db.home, root, snap, exe, automatic=True)

    def change_asset(folder, *args):
        (folder / "a.svg").write_bytes(b"<changed/>")

    monkeypatch.setattr(play, "import_project", change_asset)
    with pytest.raises(ValueError, match="Rescan"):
        db.trace(root, snap, "", exe, "", lambda: False, approval=plan, automatic=True)
    assert (root / "a.svg").read_text() == "<svg/>"
    assert not db.runs(root) and not plan.tmp.exists()


@pytest.mark.parametrize("automatic", [True, False])
def test_script_changed_before_launch(rehearsal, automatic):
    root, exe = rehearsal
    script = root / "main.gd"
    script.write_text("# original")
    db = service.Store()
    snap = db.scan(root, [], lambda *_: None, lambda: False)
    plan = launch.review(db.home, root, snap, exe, automatic=automatic)
    script.write_text("# modified")
    with pytest.raises(ValueError, match="Project code changed"):
        db.trace(
            root, snap, "", exe, "", lambda: False, approval=plan, automatic=automatic
        )
    assert not db.runs(root) and not plan.tmp.exists()
    assert not (root / "lantern_probe.gd").exists()
    assert script.read_text() == "# modified"


@pytest.mark.parametrize("en", [False, True])
def test_beacon_from_start_is_static(viewer, tmp_path, monkeypatch, en):
    w = viewer
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(service, "find_engine", lambda: pytest.fail("Engine lookup"))
    if en:
        w.language()
    w.nav[6].click()
    w.nav[0].click()
    QApplication.processEvents()
    assert w.demo.isVisible() and w.nav[0].isChecked()
    assert w.demo.text() == ("Open Beacon sample" if en else "打开示例 · Beacon")
    w.demo.setFocus()
    QTest.keyClick(w.demo, Qt.Key_Space)
    assert not w.demo.isEnabled()
    settle(w)
    assert not w.failures and w.stack.currentIndex() == 0
    assert Path(w.root) == Path(__file__).resolve().parents[1] / "examples/beacon"
    assert "main.tscn" in w.data["files"] and not w.db.runs(w.root)
    assert len(w.db.history(w.root)) == 1
    assert w.metrics[1][0].text() == "—"
    assert w.metrics[1][1].text() == ("No runs yet" if en else "暂无运行记录")


def test_missing_sample_leaves_file_picker_available(viewer, tmp_path, monkeypatch):
    w = viewer
    monkeypatch.setattr(ui, "BEACON", tmp_path / "absent" / "project.godot")
    w.language()
    QApplication.processEvents()
    assert w.demo.isHidden() and w.choose.isVisible() and w.choose.isEnabled()
    assert not w.job and not w.failures


def test_zero_observed_differs_from_no_selected_runs(viewer, rehearsal, tmp_path):
    root, _ = rehearsal
    w = viewer
    w.open_project(root)
    settle(w)
    log = tmp_path / "test.log"
    log.write_text("Godot Engine v4.7\nLoading resource: res://a.svg\n")
    w.db.trace(w.root, w.raw, "Attempt", "", log, lambda: False)
    w.update_pages()
    assert w.metrics[1][0].text() == "0.0%"
    item = w.sessions.topLevelItem(0)
    item.setCheckState(0, Qt.Unchecked)
    assert [v.text() for v in w.metrics[1]] == ["—", "未勾选记录"]
    item.setCheckState(0, Qt.Checked)
    assert w.metrics[1][0].text() == "0.0%"


@pytest.mark.parametrize("mode", ["auto", "manual", "enhanced"])
def test_missing_configured_engine_stays_static(viewer, rehearsal, monkeypatch, mode):
    root, exe = rehearsal
    w = viewer
    if mode == "manual":
        w.language()
    w.engine.setText(str(exe))
    w.open_project(root)
    settle(w)
    exe.unlink()
    monkeypatch.setattr(
        service, "find_engine", lambda: pytest.fail("Unexpected fallback")
    )
    monkeypatch.setattr(
        QInputDialog, "getText", lambda *a, **kw: pytest.fail("Premature name prompt")
    )
    w.enhanced.setChecked(mode == "enhanced")
    (w.playbtn if mode == "auto" else w.testbtn).click()
    assert len(w.failures) == 1 and not w.job
    assert w.stack.currentIndex() == 6 and w.engine.selectedText() == str(exe)
    assert ("Save settings" if w.en else "保存设置") in w.failures[0]
    assert str(exe) not in w.failures[0] and w.db.setting("engine") == str(exe)
    assert not w.db.runs(root)


def test_modified_pack_before_review_needs_rescan(rehearsal, synthetic_pack):
    pack = synthetic_pack
    exe = pack.with_suffix(".exe")
    db = service.Store()
    snapshot = db.scan(pack, [], lambda *_: None, lambda: False)
    original = db.get(snapshot["snapshot_id"])
    launch.review(db.home, pack, original, exe)
    legacy = {k: v for k, v in original.items() if k != "_cache"}
    with pytest.raises(ValueError, match="Rescan"):
        launch.review(db.home, pack, legacy, exe)

    before = pack.stat()
    pack.write_bytes(pack.read_bytes().replace(b"fixture", b"changed"))
    os.utime(pack, ns=(before.st_atime_ns, before.st_mtime_ns + 2_000_000_000))
    assert pack.stat().st_size == before.st_size
    with pytest.raises(ValueError, match="Rescan"):
        launch.review(db.home, pack, original, exe)
    assert not db.runs(pack)
    fresh = db.scan(pack, [], lambda *_: None, lambda: False)
    assert fresh["files"]["test.png"]["hash"] != original["files"]["test.png"]["hash"]
    launch.review(db.home, pack, fresh, exe)


@pytest.mark.parametrize("automatic", [False, True])
@pytest.mark.parametrize("suffix", [".import", ".uid"])
@pytest.mark.parametrize("change", ["add", "remove", "replace"])
def test_sidecar_changes_stop_before_capture(rehearsal, automatic, suffix, change):
    root, exe = rehearsal
    db = service.Store()
    side = root / ("a.svg" + suffix)
    if change != "add":
        side.write_bytes(b"uid://abcd\n")
    snap = db.scan(root, [], lambda *_: None, lambda: False)
    plan = launch.review(db.home, root, snap, exe, automatic=automatic)
    if change == "remove":
        side.unlink()
    else:
        side.write_bytes(b"uid://efgh\n")
    with pytest.raises(ValueError, match="Rescan"):
        db.trace(root, snap, "", exe, "", lambda: False, approval=plan, automatic=automatic)
    assert not db.runs(root) and not plan.tmp.exists()
    assert not (db.home / "traces").exists()
    fresh = db.scan(root, [], lambda *_: None, lambda: False)
    launch.review(db.home, root, fresh, exe).verify_project(root, lambda: False)


def test_sidecar_scope_and_import_boundary(rehearsal):
    from lantern import play

    root, exe = rehearsal
    db = service.Store()
    (root / "a.svg.import").write_bytes(b"before")
    (root / "a.svg.uid").write_bytes(b"uid://abcd\n")
    snap = db.scan(root, ["*.import"], lambda *_: None, lambda: False)
    (root / "a.svg.import").write_bytes(b"ignored")
    (root / "orphan.svg.uid").write_bytes(b"orphan")
    persisted = db.get(snap["snapshot_id"])
    launch.review(db.home, root, persisted, exe).verify_project(root, lambda: False)
    plan = launch.review(db.home, root, persisted, exe, automatic=True)
    with launch.workspace(db.home, plan):
        copied = play.copy_project(plan, lambda: False, lambda *_: None)
        plan.verify_project(plan.target, lambda: False, before_import=True)
        (plan.target / "a.svg.uid").write_bytes(b"uid://updated")
        plan.verify_project(plan.target, lambda: False, copied=copied)
    persisted["files"]["a.svg"]["_cache"].pop("sides")
    with pytest.raises(ValueError, match="Rescan"):
        launch.review(db.home, root, persisted, exe)
