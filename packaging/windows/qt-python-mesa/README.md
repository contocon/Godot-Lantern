# Qt for Python and software rendering notices

Godot Lantern for Windows uses the LGPL-3.0-only option for [PySide6 Essentials](https://pypi.org/project/PySide6-Essentials/6.12.1/) and [Shiboken6](https://pypi.org/project/shiboken6/6.12.1/), version 6.12.1, © The Qt Company Ltd and contributors. The packages and libraries retain their own license terms. The application license applies separately. See [LGPLv3](LGPL-3.0-only.txt) and [GPLv3](GPL-3.0-only.txt). You may modify these libraries, replace them with compatible builds, recombine the application with the modified libraries and reverse engineer to debug those changes.

The Shiboken library uses adapted CPython 3.7.0 code for buffer access and signature support. Copyright © 2001-2018 Python Software Foundation; All Rights Reserved. See [PSF 3.7.0](qt-python/PSF-3.7.0.txt). The two attribution records are under sources/shiboken6 in libshiboken and shibokenmodule/files.dir/shibokensupport/signature in the [Qt for Python source archive](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.1-src/pyside-setup-everywhere-src-6.12.1.tar.xz).

## Replacing libraries and rebuilding the two embedded Python modules

1. Use a fresh writable copy. The native components under _internal/PySide6 and _internal/shiboken6 can be replaced by ABI-compatible builds with the same names and relative paths. Close Lantern before replacing files.
2. The EXE also embeds the Python modules PySide6 and shiboken6. [PySide6-init.py.txt](qt-python/PySide6-init.py.txt) and [shiboken6-init.py.txt](qt-python/shiboken6-init.py.txt) are their exact editable Python sources from the Windows wheels. [Wheel records](qt-python/wheel-comparison.json) identify the upstream files. The setup source archive includes their templates and build scripts.
3. To change the embedded modules, extract the matching Lantern source ZIP to a new directory. From the project root with Python 3.13 x64, run the two setup commands below. Edit the two files inside that virtual environment using the provided sources or install your compatible modified wheels. Then run the build command with -SkipInstall so the modified packages stay in place.

~~~powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
~~~

Edit .venv/Lib/site-packages/PySide6/__init__.py and .venv/Lib/site-packages/shiboken6/__init__.py as desired.

~~~powershell
pwsh -File scripts/build.ps1 -SkipInstall
~~~

The output directory is dist/Godot-Lantern. The optional standalone game adapter can be carried over from the original bundle at probes/sts2/LanternProbe.dll. This avoids any need for a game installation when recombining the application. Keep the notices with your copy.

## Windows OpenGL fallback

The software-rendering component _internal/PySide6/opengl32sw.dll uses Mesa 11.2.2 llvmpipe and LLVM 3.6.2. See [Mesa and related notices](Mesa-llvmpipe.txt) and [LLVM notices](LLVM-3.6.2.txt). The source for the Qt notice is the [Qt attribution page](https://doc.qt.io/qt-6.12/qt-attribution-llvmpipe.html). Additional upstream LLVM notices are included for completeness.
