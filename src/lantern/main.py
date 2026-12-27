import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from PySide6 import QtSvg  # noqa: F401 - bundle SVG support
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from lantern.safe_paths import UnsafePath, local_path
from lantern.ui import Window


_STORAGE_ERRORS = (sqlite3.Error, OSError, UnsafePath)


def _separate_window(original, text):
    """Only reuse a database created here for this same unavailable home."""
    if not Path(text).is_absolute():
        raise UnsafePath
    target = local_path(text, missing=True)
    if target.is_relative_to(original) or original.is_relative_to(target):
        raise UnsafePath
    if not target.exists():
        target.mkdir()
    target = local_path(target)
    fresh = not any(target.iterdir())
    if not fresh:
        db = local_path(target / "lantern.db", root=target)
        # Checking a proposed folder must not initialize or update its database.
        uri = db.as_uri() + "?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as conn:
            row = conn.execute(
                "SELECT val FROM settings WHERE key='recovery_origin'"
            ).fetchone()
        if not row or row[0] != str(original):
            raise UnsafePath
    previous = os.environ.get("LANTERN_HOME")
    try:
        os.environ["LANTERN_HOME"] = str(target)
        window = Window()
        if fresh:
            window.db.set_setting("recovery_origin", str(original))
        return window
    finally:
        if previous is None:
            os.environ.pop("LANTERN_HOME", None)
        else:
            os.environ["LANTERN_HOME"] = previous


def startup_window():
    try:
        return Window()
    except _STORAGE_ERRORS:
        pass

    base = (
        Path(sys.executable).parent
        if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parents[2]
    )
    original = Path(os.environ.get("LANTERN_HOME", base / "data")).absolute()
    dialog = QDialog()
    dialog.setWindowTitle("无法打开本地数据 / Cannot open local data")
    layout = QVBoxLayout(dialog)

    def note(text):
        label = QLabel()
        label.setTextFormat(Qt.PlainText)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        label.setText(text)
        layout.addWidget(label)
        return label

    note(
        "请先备份原目录，再检查权限或从备份恢复。\n"
        "Back up this folder before checking permissions or restoring a backup."
    )
    note(str(original))
    note(
        "可用独立空目录继续，不会转移或覆盖原记录。\n"
        "Continue in a separate empty folder. Original records stay in place."
    )
    row = QHBoxLayout()
    layout.addLayout(row)
    folder = QLineEdit(str(original.parent / (original.name + "-recovery")))
    row.addWidget(folder)
    browse = QPushButton("浏览 / Browse")
    row.addWidget(browse)

    def choose():
        path = QFileDialog.getExistingDirectory(dialog, "数据目录 / Data folder")
        if path:
            folder.setText(path)

    browse.clicked.connect(choose)
    note(
        "下次在此选回同一目录，或用 LANTERN_HOME 指向它启动。\n"
        "Next time, select this folder again or launch with LANTERN_HOME set to it."
    )
    error = note("")
    error.hide()
    actions = QHBoxLayout()
    layout.addLayout(actions)
    actions.addStretch()
    cancel = QPushButton("退出 / Exit")
    proceed = QPushButton("继续 / Continue")
    actions.addWidget(cancel)
    actions.addWidget(proceed)
    cancel.clicked.connect(dialog.reject)
    proceed.clicked.connect(dialog.accept)
    cancel.setDefault(True)
    cancel.setFocus()
    dialog.resize(560, dialog.sizeHint().height())
    while dialog.exec() == QDialog.Accepted:
        try:
            return _separate_window(original, folder.text())
        except _STORAGE_ERRORS:
            error.setText(
                "请选择可写的本地空目录，或上次为此数据创建的目录。\n"
                "Choose a writable empty local folder or its previous recovery folder."
            )
            error.show()
            folder.selectAll()
            folder.setFocus()
    return None


def main():
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Godot Lantern")
    app.setApplicationVersion("0.4.1")
    app.setStyle("Fusion")
    app.setFont(QFont("Microsoft YaHei UI", 10))
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    app.setWindowIcon(QIcon(str(base / "assets/lantern.svg")))
    window = startup_window()
    if window is None:
        return 1
    window.show()
    if len(sys.argv) == 2:
        window.open_project(sys.argv[1])
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
