# Third-party components · 第三方组件

Godot Lantern and Beacon are distributed under [MITNC-1.0](LICENSE). Third-party components, their modifications, documentation, and source archives retain their own licenses. The project's exclusions apply only to the project's own work.

提灯和 Beacon 的自有代码采用 MITNC-1.0。各第三方库、库的修改及对应源码保留各自许可。你可以修改、替换和重新链接这些库，并为调试修改进行逆向分析。

## Qt, PySide6 and Shiboken6

This package uses Qt Core, Gui, Widgets, Network, SVG, related plugins and translations, PySide6 Essentials and Shiboken6 6.12.1, © The Qt Company Ltd and contributors, under [LGPLv3](packaging/licenses/LGPL-3.0-only.txt). See also [GPLv3](packaging/licenses/GPL-3.0-only.txt). You may modify and replace these libraries, recombine or relink Lantern with compatible modified versions, and reverse engineer for debugging those changes. Native libraries remain replaceable under _internal. The executable embeds two Python initializer modules.

- [Rebuild instructions](RELINK.md) and [the editable initializer modules](packaging/windows/qt-python-mesa/README.md)
- [Qt third-party acknowledgments](packaging/windows/licenses/Qt-6.12.1/README.md), [Mesa](packaging/windows/qt-python-mesa/Mesa-llvmpipe.txt) and [LLVM](packaging/windows/qt-python-mesa/LLVM-3.6.2.txt)
- Download `Godot-Lantern-0.4.2-beta-mitnc-source.zip` and `Qt-6.12.1-source-archives.zip` free of charge from the [same release as this package](https://github.com/contocon/Godot-Lantern/releases/tag/v0.4.2-beta-mitnc). [Upstream sources and SHA-256](packaging/windows/licenses/Qt-6.12.1/SOURCES.txt) include qtbase, qtsvg, qtimageformats, qttranslations and pyside-setup (including Shiboken). Keep the matching sources available when redistributing.

## Windows x64

[Python, PyInstaller and included components](packaging/windows/RUNTIME-NOTICES.md) · [Windows additional conditions](packaging/windows/WINDOWS-TERMS.txt)

This build relies on Windows 10/11 for the UCRT and on the system x64 Visual C++ v14 runtime. It does not supply separate Microsoft runtime DLLs. Obtain the [supported Microsoft x64 runtime](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist) from Microsoft if needed. Microsoft code embedded in the Windows build of CPython remains subject to its additional terms. Distributors must require external end users and further distributors to agree to equivalent protections for that code.

This distribution includes no game data, Godot engine, or .NET runtime. LanternProbe is compiled from the supplied project source. Only run software and projects you trust.

## Windows installer

The optional installer was created with [Inno Setup](https://jrsoftware.org/), copyright © 1997–2026 Jordan Russell. Portions copyright © 2000–2026 Martijn Laan. See [Inno Setup license](installer/INNO-LICENSE.txt).
