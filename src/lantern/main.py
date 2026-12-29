import hashlib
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
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from lantern.safe_paths import UnsafePath, checked_input, local_path
from lantern.ui import Window


_STORAGE_ERRORS = (sqlite3.Error, OSError, UnsafePath)
# Review changes to packaging/windows/WINDOWS-TERMS.txt before updating this
# digest. Ignore the optional UTF-8 BOM and Git's Windows line endings.
_TERMS_SHA256 = "c2ca00bc478cdd26f8b2e5b273a13ee1e6f5b74082b538868dab78791b52364b"


def _terms_receipt():
    """Keep consent per user, outside the portable payload and project data."""
    profile = os.environ.get("LOCALAPPDATA")
    if not profile or not Path(profile).is_absolute():
        return None
    folder = Path(profile) / "Godot Lantern" / "terms"
    return local_path(folder / f"{_TERMS_SHA256}.accepted", missing=True)


def _ask_terms(text):
    dialog = QDialog()
    dialog.setWindowTitle("Windows 附加条款 / Windows additional terms")
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel("提灯 · Godot Lantern    /    WINDOWS-TERMS.txt"))
    body = QPlainTextEdit()
    body.setReadOnly(True)
    body.setTabChangesFocus(True)
    body.setPlainText(text)
    layout.addWidget(body, 1)
    choice = QCheckBox("我已阅读并同意上述条款 / I have read and agree to these terms")
    layout.addWidget(choice)
    row = QHBoxLayout()
    layout.addLayout(row)
    row.addStretch()
    decline = QPushButton("不同意并退出 / Decline and exit")
    proceed = QPushButton("同意并继续 / Agree and continue")
    row.addWidget(decline)
    row.addWidget(proceed)
    decline.clicked.connect(dialog.reject)
    proceed.clicked.connect(dialog.accept)
    proceed.setEnabled(False)
    choice.toggled.connect(proceed.setEnabled)
    decline.setDefault(True)
    decline.setFocus()
    bounds = dialog.screen().availableGeometry()
    dialog.resize(min(740, bounds.width() - 28), min(600, bounds.height() - 48))
    return dialog.exec() == QDialog.Accepted and choice.isChecked()


def windows_terms(folder, *, interactive):
    """Check the reviewed text even on repeat launches. Never auto-accept."""
    try:
        with checked_input(folder / "WINDOWS-TERMS.txt", limit=65536) as stream:
            text = stream.read().decode("utf-8-sig").replace("\r\n", "\n")
        if hashlib.sha256(text.encode("utf-8")).hexdigest() != _TERMS_SHA256:
            raise ValueError
    except (OSError, ValueError):
        if interactive:
            QMessageBox.critical(
                None,
                "提灯 / Godot Lantern",
                "无法核对程序旁的 WINDOWS-TERMS.txt。请重新完整解压或安装提灯。\n"
                "Cannot verify WINDOWS-TERMS.txt beside the EXE. "
                "Extract the entire archive again or reinstall Godot Lantern.",
            )
        return False

    expected = _TERMS_SHA256.encode("ascii")
    try:
        receipt = _terms_receipt()
        if receipt is not None:
            with checked_input(receipt, limit=len(expected)) as stream:
                saved = stream.read()
            if saved == expected:
                return True
    except (OSError, ValueError):
        pass
    if not interactive or not _ask_terms(text):
        return False
    try:
        receipt = _terms_receipt()
        if receipt is not None:
            receipt.parent.mkdir(parents=True, exist_ok=True)
            with local_path(receipt, missing=True).open("xb") as stream:
                stream.write(expected)
    except (OSError, ValueError):
        # Consent is still valid for this run. Never replace an existing file.
        pass
    return True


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
    app.setApplicationVersion("0.5.0")
    app.setStyle("Fusion")
    app.setFont(QFont("Microsoft YaHei UI", 10))
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    app.setWindowIcon(QIcon(str(base / "assets/lantern.svg")))
    if getattr(sys, "frozen", False) and not windows_terms(
        Path(sys.executable).parent, interactive=app.platformName() == "windows"
    ):
        return 1
    window = startup_window()
    if window is None:
        return 1
    window.show()
    if len(sys.argv) == 2:
        window.open_project(sys.argv[1])
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
