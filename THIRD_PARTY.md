# Runtime notices

[MITNC-1.0](LICENSE) covers Lantern and Beacon. Third-party components retain their own licenses. No Godot executable or third-party game is distributed here. Python and Qt are separate, unmodified components.

- CPython 3.13 x64, Python Software Foundation License and included notices. The Windows bundle includes licenses/Python.txt. [Source and release archive](https://www.python.org/downloads/source/).
- PySide6 Essentials, Shiboken6 and Qt 6.12.1, © The Qt Company Ltd and contributors. We use the LGPL v3 option. See [Qt for Python](https://code.qt.io/cgit/pyside/pyside-setup.git/tree/?h=v6.12.1), [Qt sources](https://download.qt.io/archive/qt/6.12/6.12.1/single/), [Qt attribution index](https://doc.qt.io/qt-6/licenses-used-in-qt.html) and the GPLv3 and LGPLv3 texts in packaging/licenses (licenses/ in the bundle). The program dynamically loads Qt Core, Gui, Widgets, Network, SVG and their plugins. You may replace compatible libraries under _internal, modify them, reverse engineer for debugging such changes and rebuild with scripts/build.ps1. Keep DLLs and plugins replaceable. No signature enforcement by Lantern.
- PyInstaller 6.22.3 bootloader, GPL with the distribution exception described in licenses/PyInstaller.txt in the bundle. [Terms](https://pyinstaller.org/en/stable/license.html).
- Windows runtime components come from the Python and Qt Windows distributions. See [Microsoft runtime redistribution](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files).

pytest, psutil and Pillow are development tools. Before public redistribution verify the exact DLL and plugin inventory, applicable embedded library notices, corresponding source availability for the exact builds, and Microsoft runtime redistribution rights. Release operators should mirror corresponding sources alongside downloads.
