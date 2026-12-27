# Python runtime and Windows notes

This copy of Godot Lantern uses CPython 3.13.17 for Windows x64, a selection of its standard library, and PyInstaller 6.22.3. The application uses frozen Python modules, and the package omits unused modules. The original interpreter DLL is included unchanged. For Microsoft code included with Python, the additional terms in [Python.txt](licenses/Python.txt) under “Additional Conditions for this Windows binary build” apply. Preserve these terms when redistributing.

- [Python binary distribution terms](licenses/Python.txt) and [incorporated software notices](licenses/CPython-3.13.17-license.rst) from the [CPython 3.13.17 source tree](https://github.com/python/cpython/blob/v3.13.17/Doc/license.rst). The documentation also describes optional modules absent from this build.
- [Expat 2.8.5 notice](licenses/Expat.txt) from [CPython's included parser](https://github.com/python/cpython/blob/v3.13.17/Modules/expat/COPYING), [zlib 1.3.1](licenses/zlib.txt), [Unicode data](licenses/Unicode.txt), [libffi](licenses/libffi.txt), and [OpenSSL 3.5.9](licenses/OpenSSL.txt). The package includes liblzma, the public-domain library described in [XZ Utils 5.2.5](licenses/XZ-5.2.5-COPYING.txt). [SQLite 3.50.4](https://www.sqlite.org/copyright.html) is in the public domain.
- [PyInstaller terms](licenses/PyInstaller.txt) include the bootloader exception and Apache 2.0 terms for runtime hooks.
- LanternProbe is a project-built adapter targeting .NET 9. Its references to the game and GodotSharp assemblies are resolved by the host. The game, those assemblies, and the .NET runtime are external.

If Windows reports a missing Visual C++ v14 runtime DLL, install Microsoft's [supported x64 redistributable](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist) from Microsoft. This package does not install system components.
