"""Exercise real pack scans and UI evidence without launching any game."""

import struct
import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox

from lantern.ui import Window


def pack(path, payload=b"texture"):
    files = {
        "scene.tscn": b'[gd_scene format=3]\n[ext_resource path="res://picture.png" type="Texture2D" id="1"]\n',
        "picture.png.import": b'[remap]\npath="res://.godot/imported/a.ctex"\n',
        ".godot/imported/a.ctex": payload,
    }
    data = bytearray()
    directory = bytearray(struct.pack("<I", len(files)))
    for name, content in files.items():
        raw = name.encode()
        raw += bytes(-len(raw) % 4)
        directory.extend(struct.pack("<I", len(raw)) + raw)
        directory.extend(struct.pack("<QQ16sI", len(data), len(content), bytes(16), 0))
        data.extend(content)
    header = struct.pack("<4s5I2Q", b"GDPC", 3, 4, 5, 1, 2, 112, 112 + len(data))
    path.write_bytes(header.ljust(112, b"\0") + data + directory)


def settle(window):
    end = time.monotonic() + 20
    while window.job and time.monotonic() < end:
        QTest.qWait(10)
    assert not window.job
    assert not window.failures


@pytest.fixture
def viewer(tmp_path, monkeypatch):
    monkeypatch.setenv("LANTERN_HOME", str(tmp_path / "db"))
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    window = Window()
    window.failures = []
    monkeypatch.setattr(window, "error", window.failures.append)
    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.resize(890, 448)
    window.show()
    path = tmp_path / "示例 主包.pck"
    pack(path)

    def choose(*args):
        assert "*.pck" in args[-1]
        return str(path), ""

    monkeypatch.setattr(QFileDialog, "getOpenFileName", choose)
    window.choose.click()
    settle(window)
    try:
        yield window, path
    finally:
        window.close()
        app.processEvents()


def test_pack_viewer(viewer, monkeypatch):
    w, path = viewer
    assert w.packed and "PCK v3" in w.info.text()
    assert str(path.stat().st_size) in w.cache.text()
    assert w.files.table.isColumnHidden(7)
    assert w.files.filter.findData("reachable") == -1
    assert w.tree.topLevelItem(0).child(0).text(0) == ".godot/imported/a.ctex"
    w.files.search.setText("picture.png")
    assert w.files.model.rowCount() == 2
    log = path.with_suffix(".log")
    log.write_text("Godot Engine v4.5.1\nLoading resource: res://picture.png\n")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(log), ""))
    monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kw: ("headless", True))
    w.importbtn.click()
    settle(w)
    assert w.sessions.topLevelItem(0).text(2) == "1"
    assert w.data["stats"]["observed"] == 0
    assert w.observed.model.items[0][0] == ".godot/imported/a.ctex"
    w.files.filter.setCurrentIndex(w.files.filter.findData("attempt"))
    assert w.files.model.rowCount() == 1
    pack(path, b"texture2")
    w.scanbtn.click()
    settle(w)
    w.compare.click()
    settle(w)
    assert "包体变化" in w.summary.text()
    assert w.changes.model.items[0][0] == ".godot/imported/a.ctex"
    w.language()
    assert "Entry size" in w.total_caption.text()
    demo = path.parent / "source"
    demo.mkdir()
    (demo / "project.godot").write_text('[application]\nconfig/name="demo"\n')
    w.open_project(demo)
    settle(w)
    assert not w.packed and w.total_caption.text() == "Source size"
    assert not w.files.table.isColumnHidden(7)
    assert w.files.filter.findData("reachable") >= 0


def test_pack_launch_guard(viewer, monkeypatch):
    w, path = viewer
    monkeypatch.setattr(w.db, "trace", lambda *_: pytest.fail("Launch guard bypassed"))
    w.testbtn.click()
    assert w.failures.pop()
    exe = path.with_suffix(".exe")
    exe.touch()
    monkeypatch.setattr(
        QFileDialog, "getOpenFileName", lambda *_: (str(path.parent / "other.exe"), "")
    )
    w.testbtn.click()
    assert w.failures.pop()
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(exe), ""))
    monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kw: ("pack", True))
    prompts = []
    monkeypatch.setattr(
        QMessageBox, "exec", lambda dialog: prompts.append(dialog.text())
    )
    w.testbtn.click()
    assert str(exe) in prompts[0] and "存档" in prompts[0]
    assert not w.job and not w.db.runs(path)
    assert not w.db.setting("engine", "")
