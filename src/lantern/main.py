import sys
from pathlib import Path

from PySide6 import QtSvg  # noqa: F401 - bundle SVG support
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication

from lantern.ui import Window


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Godot Lantern")
    app.setApplicationVersion("0.4.1")
    app.setStyle("Fusion")
    app.setFont(QFont("Microsoft YaHei UI", 10))
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    app.setWindowIcon(QIcon(str(base / "assets/lantern.svg")))
    window = Window()
    window.show()
    if len(sys.argv) == 2:
        window.open_project(str(Path(sys.argv[1]).absolute()))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
